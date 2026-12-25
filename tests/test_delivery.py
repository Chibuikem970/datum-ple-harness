"""Independent temporary files, synthetic service calls and a small parametric network."""

import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audit import inspect
from campus import render
from harness import Driver, shrink, system, user
from network_check import route_check
from taskbridge import Cancelled


class FakeSession:
    mcp_servers = []
    workdir = "/app"
    instruction = "Prepare an evidence file."
    final_message = ""

    def __init__(self, directory):
        self.root = Path(directory)
        self.events = []

    def time_left(self):
        return 300

    async def log(self, msg):
        self.events.append(msg)

    async def write_file(self, path, content, append=False):
        p = self.root / path
        p.parent.mkdir(exist_ok=True, parents=True)
        with p.open("a" if append else "w") as f:
            return f.write(content)

    async def exec(self, command, timeout):
        # Only execute the two implementation-owned offline checks.
        args = shlex.split(command)
        assert args[:2] == ["python3", "-c"]
        assert args[2].startswith(
            ("import hashlib,json,pathlib,sys", '"""File integrity inspection.')
        )
        r = subprocess.run(
            [sys.executable, *args[1:]],
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=self.root,
        )
        return dict(exit_code=r.returncode, output=r.stdout, truncated=False)


def reply(text="", actions=()):
    msg = {"role": "assistant", "content": text}
    if actions:
        msg["tool_calls"] = [
            dict(
                id=str(i),
                type="function",
                function=dict(name=k, arguments=json.dumps(v)),
            )
            for i, (k, v) in enumerate(actions)
        ]
    return SimpleNamespace(
        message=SimpleNamespace(model_dump=lambda **kw: msg, content=text),
        finish_reason="tool_calls" if actions else "stop",
    )


class Handoff(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.s = FakeSession(d.name)
        with patch.dict(os.environ, {"MODEL_NAME": "fixture", "DATUM_REVIEW": "0"}):
            self.d = Driver(self.s, None)
        self.d.baseline = {}

    async def test_incomplete_audit(self):
        self.d.b.paths["sample.json"] = "output"
        self.s.exec = AsyncMock(
            return_value=dict(output="", exit_code=0, truncated=True)
        )
        errors = await self.d.delivery_errors()
        self.assertIn("no readable", str(errors))

    async def test_cancel_propagates(self):
        self.d.b.paths["sample.json"] = "output"
        self.s.exec = AsyncMock(side_effect=Cancelled)
        with self.assertRaises(Cancelled):
            await self.d.delivery_errors()

    async def test_post_registration_checks(self):
        issue = dict(path="sample.zip", requirement="compressed", members="data.json")
        await self.d.b.call("issue", issue)
        await self.d.b.call(
            "issue", dict(path="sample.zip", requirement="edited description")
        )
        for raw, expected in (("{", True), ('{"a":2}', False), ('{"a":1,"a":2}', True)):
            with zipfile.ZipFile(self.s.root / issue["path"], "w") as z:
                z.writestr("data.json", raw)
            self.assertEqual(bool(await self.d.delivery_errors()), expected)

    async def test_repair_review_off(self):
        self.d.ask = AsyncMock(
            side_effect=[
                reply(
                    actions=[
                        ("issue", dict(path="answer.json", requirement="structured")),
                        ("write", dict(path="answer.json", content="{")),
                    ]
                ),
                reply("done"),
                reply(
                    actions=[("write", dict(path="answer.json", content='{"count":1}'))]
                ),
                reply("fixed"),
            ]
        )
        self.assertEqual(await self.d.run(), "fixed")
        self.assertIn("JSONDecodeError", str(self.s.events))

    async def test_final_budget(self):
        self.d.ask = AsyncMock(
            side_effect=[
                reply(actions=[("issue", dict(path="report.pdf", requirement="memo"))]),
                None,
            ]
        )
        self.assertIn("Incomplete", await self.d.run())

    async def test_unchanged(self):
        self.s.instruction = "Save to output/model.py"
        await self.s.write_file("output/model.py", "print(0)")
        self.d.ask = AsyncMock(side_effect=[reply("done")] * 4)
        self.assertIn("unchanged", await self.d.run())

    async def test_corrected_source(self):
        self.s.instruction = "Save to output/model.py"
        await self.s.write_file("output/model.py", "print(0)")

        def code(t):
            return reply(actions=[("write", dict(path="output/model.py", content=t))])

        self.d.ask = AsyncMock(
            side_effect=[
                code("return 2"),
                reply("done"),
                code("print(2)"),
                reply("fixed"),
            ]
        )
        self.assertEqual(await self.d.run(), "fixed")
        self.assertIn("SyntaxError", str(self.s.events))

    async def test_negative_finding_not_a_delivery_error(self):
        await self.d.b.call(
            "margin",
            dict(
                label="clash",
                source="fixture",
                value=100,
                unit="mm",
                limit=0.2,
                limit_unit="m",
                op=">=",
            ),
        )
        await self.d.b.call("issue", dict(path="assessment.txt", requirement="finding"))
        await self.s.write_file("assessment.txt", "100 mm falls short of 200 mm.")
        self.assertEqual([], await self.d.delivery_errors())

    def test_vision_compaction(self):
        messages = [system("s"), user("job"), user("a" * 365000)]
        round_ = [
            dict(
                role="assistant",
                tool_calls=[dict(id="draw", extra_content={"signature": "hello"})],
            ),
            dict(role="tool", tool_call_id="draw", content="Attached"),
            user([dict(type="image_url", image_url={"url": "a" * 3900000})]),
        ]
        for force in [True, False]:
            self.assertEqual(shrink(messages + round_, self.d.b, force)[-3:], round_)
        self.assertEqual(shrink(messages[:2] + round_, self.d.b), messages[:2] + round_)

    async def test_folder_unchanged_then_corrected(self):
        self.s.instruction = (
            "Save the files that make up your answer under `output/` in this workspace."
        )
        await self.s.write_file("output/template.txt", "starter")
        self.d.ask = AsyncMock(
            side_effect=[
                reply("done"),
                reply(actions=[("write", dict(path="output/new.json", content="bad"))]),
                reply("done"),
                reply(actions=[("write", dict(path="output/new.json", content="{}"))]),
                reply("corrected"),
            ]
        )
        self.assertEqual(await self.d.run(), "corrected")
        self.assertIn("No new or changed", str(self.s.events))
        self.assertIn("JSONDecodeError", str(self.s.events))
        self.assertEqual(set(self.d.b.paths), {"output/new.json"})

    def test_folder_scope(self):
        from delivery import output_folder

        self.assertIsNone(output_folder("Read the file in output/ and summarize."))
        self.assertIsNone(output_folder("Put files into /tmp/output/ for testing."))
        self.assertEqual(
            output_folder("Write the report to submission/."), "submission"
        )

    def test_normalized_paths(self):
        for names in [("x/y", "x//y"), ("C:/log",), ("../bad",)]:
            target = self.s.root / "package.zip"
            with zipfile.ZipFile(target, "w") as z:
                for name in names:
                    z.writestr(name, b"value")
            self.assertTrue(inspect(target)["errors"])


class Geometry(unittest.TestCase):
    def setUp(self):
        program = [
            dict(id=k, type=t, phase=n, min_area_m2=1)
            for k, t, n in [
                ("S", "substation", 1),
                ("H1", "data_hall", 1),
                ("H2", "data_hall", 2),
            ]
        ]
        self.data = dict(
            program=program,
            site=dict(utility_entries=[dict(kind="power", point=[-2, 0])]),
            objective=dict(weights=dict(mv_cable_length=2, road_length=0.25)),
        )
        self.stats = dict(road_m=8.0, costs=[10.0, 14.0])
        self.net = dict(
            graph=dict(
                nodes=["GRID", "S", "H1", "H2"],
                edges=[
                    dict(u=u, v=v, via=str(i))
                    for i, (u, v) in enumerate(
                        [("GRID", "S"), ("S", "H1"), ("S", "H2")]
                    )
                ],
            ),
            networks=[
                dict(id="r", type="road", width_m=1, geom=[[0, -1], [8, -1]], phase=1)
            ]
            + [
                dict(id=str(i), type="mv_power", geom=pts, phase=program[i]["phase"])
                for i, pts in enumerate(
                    [[[-2, 0], [0, 0]], [[1, 0], [3, 0]], [[0, 1], [0, 3]]]
                )
            ],
        )
        self.solids = [
            (p, [(x, y), (x + 1, y), (x + 1, y + 1), (x, y + 1)], 4.0, 1)
            for p, (x, y) in zip(program, [(0, 0), (3, 0), (0, 3)])
        ]

    def check(self):
        template = "DATA;\n#1=IFCSITE();\n#2=IFCGEOMETRICREPRESENTATIONCONTEXT();\n#3=IFCPROPERTYSINGLEVALUE('json',$,$,$);\nENDSEC;"
        return route_check(
            render(template, self.solids, self.net), self.data, self.stats
        )

    def test_serialized(self):
        self.assertEqual(self.check()["cable_m"], 6.0)

    def test_bad_phase(self):
        self.net["networks"][-1]["phase"] = 1
        with self.assertRaisesRegex(ValueError, "phase"):
            self.check()

    def test_bad_cost(self):
        self.net["networks"][0]["geom"].insert(1, [3, 3])
        with self.assertRaisesRegex(ValueError, "road"):
            self.check()

    def test_missing_connection(self):
        self.net["graph"]["edges"].pop()
        with self.assertRaisesRegex(ValueError, "feed"):
            self.check()

    def test_missing_building(self):
        self.solids.pop()
        with self.assertRaisesRegex(ValueError, "building"):
            self.check()
