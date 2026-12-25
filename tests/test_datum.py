"""Offline tests. All inputs fabricated for software testing, never PLE data or scores."""

import asyncio
import base64
import json
import os
import random
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import taskbridge
from audit import inspect
from harness import shrink, solve, system, user
from websockets.asyncio.client import connect
from websockets.asyncio.server import serve
from workbench import Workbench, equivalents, margin


class Measures(unittest.TestCase):
    def test_different_dimensions(self):
        with self.assertRaises(ValueError):
            margin("a", "test", 1, "kW", "<=", 1, "kVA")

    def test_clearance(self):
        a = margin("a", "test", "0.25", "m", ">=", 260, "mm")
        self.assertFalse(a["passed"])
        self.assertEqual(float(a["margin"]), -10)

    def test_equivalents(self):
        self.assertIn("1230 mm", equivalents("length 1.23 metres"))
        self.assertIn("-1750 W", equivalents("load -1.75 kW"))
        self.assertEqual(
            "", equivalents("1,250 m, 3 m/s, 7 m², 5 cm^2 and 9 in this area")
        )
        self.assertIn("304.8 mm", equivalents("12 inches"))

    def test_boundary(self):
        for op, ok in [
            ("<", False),
            ("<=", True),
            ("==", True),
            (">", False),
            (">=", True),
        ]:
            self.assertEqual(
                margin("b", "test", 1, "ft", op, "304.8", "mm")["passed"], ok
            )

    def test_invalid(self):
        for bad in ["NaN", "1E9000", "Infinity"]:
            with self.assertRaises(ValueError):
                margin("a", "test", bad, "mm", ">", 0, "mm")

    def test_pairwise_crosscheck(self):
        self.assertIn("difference 300 W", equivalents("input 2 kW, output 1700 W"))
        self.assertIn("above", equivalents("1 kV and 990 V"))
        self.assertNotIn("difference", equivalents("1 m, 2 m, 3 m"))
        self.assertNotIn("difference", equivalents("2 kVA and 3 kW"))
        self.assertNotIn("difference", equivalents("2 kW and 3 kW", compare=False))

    def test_unit_randomized(self):
        rng = random.Random(4)
        for _ in range(1000):
            a, b = rng.randint(-800, 800), rng.randint(-800000, 800000)
            r = margin("c", "test", a, "kN", "<=", b, "N")
            self.assertEqual(r["passed"], 1000 * a <= b)

    def test_context(self):
        s = type("S", (), {"mcp_servers": []})()
        w = Workbench(s)
        w.notes["important"] = "appendix B page 7"
        msgs = [system("s"), user("job")] + [user("z" * 400000)]
        after = shrink(msgs, w)
        self.assertEqual(after[:2], msgs[:2])
        self.assertIn("appendix B", str(after))
        self.assertLess(len(str(after)), 1000)


class Packages(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.root = Path(self.d.name)

    def test_missing(self):
        self.assertTrue(inspect(self.root / "missing")["errors"])

    def test_bad_files(self):
        for filename, data in [
            ("a.pdf", b"%PDF-1.7"),
            ("a.py", b"if:"),
            ("a.json", b'{"x":NaN}'),
            ("a.docx", b"bad"),
            ("a.ifc", b"ISO-10303-21;"),
            ("a.md", b"   "),
        ]:
            f = self.root / filename
            f.write_bytes(data)
            self.assertTrue(inspect(str(f))["errors"], filename)

    def test_zip(self):
        path = self.root / "z.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("../bad", "oops")
        self.assertTrue(inspect(path)["errors"])
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("data.csv", "x,y\n1,2\n")
        self.assertFalse(inspect(path)["errors"])

    def test_cells(self):
        path = self.root / "book.xlsx"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("[Content_Types].xml", "<Types/>")
            z.writestr("xl/workbook.xml", "<workbook/>")
            z.writestr(
                "xl/worksheets/sheet1.xml",
                '<worksheet><c r="B1" t="e"><v>#REF!</v></c><c r="A1"><f>1+2</f></c></worksheet>',
            )
        report = inspect(path)
        self.assertIn("B1", str(report["errors"]))
        self.assertEqual(1, report["formulas"])
        self.assertTrue(report["warnings"])


class Handoff(unittest.IsolatedAsyncioTestCase):
    async def test_readback_and_staleness(self):
        import shlex
        import subprocess

        class Driver:
            mcp_servers = []

            async def exec(self, cmd, seconds):
                if cmd == "test only":
                    return dict(output="test", exit_code=0)
                args = shlex.split(cmd)
                self.last = args
                assert args[:2] == ["python3", "-c"]
                assert args[2] == Path(inspect.__code__.co_filename).read_text()
                cp = subprocess.run(
                    [sys.executable] + args[1:],
                    text=True,
                    capture_output=True,
                    timeout=seconds,
                )
                return dict(output=cp.stdout, exit_code=cp.returncode)

        b = Workbench(Driver())
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "My Engineer's File.zip"
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("model.json", "{")
            await b.call(
                "issue",
                dict(
                    path=str(path),
                    requirement="two files",
                    members="model.json\nprices.csv",
                ),
            )
            await b.call("probe", dict(name="trial", command="test only"))
            await b.call("shell", dict(command="test only"))
            result = await b.inspect()
            self.assertIn("invalid model.json", result)
            self.assertIn("missing member prices.csv", result)
            self.assertIn("Possible changes", result)

    async def test_replacing_result(self):
        b = Workbench(type("Fake", (), dict(mcp_servers=[]))())
        rec = dict(
            label="gap",
            source="drawing",
            unit="m",
            value="0.1",
            op=">=",
            limit=90,
            limit_unit="mm",
        )
        await b.call("margin", rec)
        self.assertTrue(b.checks["limit/gap"]["passed"])
        rec["unit"] = "kg"
        with self.assertRaises(ValueError):
            await b.call("margin", rec)
        self.assertFalse(b.checks["limit/gap"]["passed"])


class Service(unittest.IsolatedAsyncioTestCase):
    """Local loopback model and evaluator. Only process fixed messages; never run generated shell code."""

    async def replay(
        self,
        script,
        mode="write",
        review="1",
        brief="Write a file requested by this test.",
    ):
        requests, frames = [], []

        async def model(reader, writer):
            headers = await reader.readuntil(b"\r\n\r\n")
            n = int(
                next(
                    x
                    for x in headers.lower().splitlines()
                    if x.startswith(b"content-length:")
                ).split(b":")[1]
            )
            payload = json.loads(await reader.readexactly(n))
            requests.append(payload)
            step = script[len(requests) - 1]
            data = {"role": "assistant", "content": None}
            if isinstance(step, str):
                data["content"] = step
            elif isinstance(step, list):
                data["tool_calls"] = [
                    dict(
                        id="t" + str(i),
                        type="function",
                        function=dict(name=k, arguments=json.dumps(v)),
                        extra_content={"google": {"thought_signature": "demo"}},
                    )
                    for i, (k, v) in enumerate(step)
                ]
            error = isinstance(step, dict)
            body = json.dumps(
                step
                if error
                else dict(
                    id="test",
                    object="chat.completion",
                    created=1,
                    model="fixture",
                    choices=[
                        dict(
                            index=0,
                            message=data,
                            finish_reason="stop"
                            if isinstance(step, str)
                            else "tool_calls",
                        )
                    ],
                    usage=dict(prompt_tokens=31, completion_tokens=12, total_tokens=43),
                )
            ).encode()
            status = "400 Bad Request" if error else "200 OK"
            writer.write(
                f"HTTP/1.1 {status}\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode()
                + body
            )
            await writer.drain()
            writer.close()

        endpoint = await asyncio.start_server(model, "127.0.0.1", 0)
        port = endpoint.sockets[0].getsockname()[1]
        env = dict(
            DATUM_KIT_TEST=os.getenv("DATUM_KIT_TEST", ""),
            MODEL_NAME="gemini-4-neon",
            MODEL_BASE_URL=f"http://127.0.0.1:{port}/v1",
            MODEL_API_KEY="offline",
            DATUM_REVIEW=review,
            NO_PROXY="127.0.0.1",
            no_proxy="127.0.0.1",
        )

        async def handler(ws):
            await taskbridge._session(ws, solve)

        async with (
            endpoint,
            serve(handler, "127.0.0.1", 0, ping_interval=None) as server,
        ):
            url = "ws://127.0.0.1:" + str(server.sockets[0].getsockname()[1])
            with patch.dict(os.environ, env, clear=True):
                async with connect(url, proxy=None) as ws:
                    apps = (
                        [dict(name="records", url="http://127.0.0.1:8080/mcp/")]
                        if mode == "app"
                        else []
                    )
                    await ws.send(
                        json.dumps(
                            dict(
                                type="task",
                                protocol=1,
                                session="fixture",
                                instruction=brief,
                                workdir="/app",
                                limits={"agent_timeout_sec": 120},
                                mcp_servers=apps,
                            )
                        )
                    )
                    if mode == "cancel":
                        await ws.send(json.dumps(dict(type="cancel", reason="timeout")))
                    while True:
                        frame = json.loads(await asyncio.wait_for(ws.recv(), 12))
                        frames.append(frame)
                        if os.getenv("DATUM_KIT_TEST"):
                            from kit import protocol as p

                            parsed = p.parse_frame(json.dumps(frame))
                            if frame["type"] == "usage":
                                p.check_usage(parsed)
                            elif frame["type"] not in ("done", "error", "log"):
                                p.check_request(parsed)
                        kind = frame["type"]
                        if kind in ("done", "error"):
                            break
                        if kind in ("usage", "log"):
                            continue
                        r = dict(type="result", id=frame["id"], ok=True)
                        if kind == "write_file":
                            r.update(size=len(base64.b64decode(frame["content_b64"])))
                        elif kind == "exec":
                            r.update(
                                exit_code=0,
                                output=json.dumps({"path":"sample.txt", "bytes":3, "errors":[], "warnings":[]}),
                                truncated=False,
                            )
                        elif kind == "http":
                            req = json.loads(base64.b64decode(frame["body_b64"]))
                            answer = {
                                "initialize": {"protocolVersion": "2025-06-18"},
                                "tools/list": {
                                    "tools": [
                                        dict(
                                            name="lookup",
                                            inputSchema=dict(
                                                type="object", properties={}
                                            ),
                                        )
                                    ]
                                },
                                "tools/call": {
                                    "content": [
                                        dict(type="text", text="fixture response")
                                    ]
                                },
                            }.get(req["method"])
                            raw = (
                                (
                                    "data: "
                                    + json.dumps(
                                        dict(
                                            jsonrpc="2.0",
                                            id=req.get("id"),
                                            result=answer,
                                        )
                                    )
                                    + "\n\n"
                                ).encode()
                                if answer
                                else b""
                            )
                            r.update(
                                status=200 if answer else 202,
                                headers={"Content-Type": "text/event-stream"},
                                body_b64=base64.b64encode(raw).decode(),
                                truncated=False,
                            )
                        else:
                            self.fail(kind)
                        await ws.send(json.dumps(r))
        self.assertEqual(frames[-1]["type"], "done", str(frames[-1]))
        return requests, frames

    async def test_short_job(self):
        requests, frames = await self.replay(
            [[("write", dict(path="note.txt", content="cobalt"))], "done"],
            brief="Put cobalt in note.txt and reply briefly.",
        )
        self.assertEqual(
            {"shell", "write"},
            {tool["function"]["name"] for tool in requests[0]["tools"]},
        )
        self.assertEqual(frames[-1]["final_message"], "done")

        self.assertEqual(requests[0]["tool_choice"], "required")
        self.assertEqual(requests[1]["tool_choice"], "auto")

    async def test_force_fallback(self):
        req, frames = await self.replay(
            [
                {
                    "error": {
                        "message": "tool_choice unsupported",
                        "type": "invalid_request_error",
                    }
                },
                [("write", dict(path="a.txt", content="ab"))],
                "done",
            ],
            brief="Write ab in a.txt.",
        )
        self.assertEqual(req[0]["tool_choice"], "required")
        self.assertEqual(req[1]["tool_choice"], "auto")
        self.assertEqual(frames[-1]["final_message"], "done")

    async def test_file_and_usage(self):
        req, frames = await self.replay(
            [[("write", {"path": "sample.txt", "content": "sample"})], "finished"]
        )
        self.assertEqual("finished", frames[-1]["final_message"])
        self.assertEqual(2, len([f for f in frames if f["type"] == "usage"]))
        self.assertIn("thought_signature", str(req[1]))
        self.assertEqual(
            b"sample",
            base64.b64decode(
                next(f for f in frames if f["type"] == "write_file")["content_b64"]
            ),
        )

    async def test_review_repairs(self):
        calls = [
            [
                ("issue", dict(path="sample.txt", requirement="text")),
                ("write", dict(path="sample.txt", content="old")),
            ],
            "draft",
            "missing unit",
            [("write", dict(path="sample.txt", content="12 mm")), ("inspect", {})],
            "repaired",
        ]
        req, frames = await self.replay(calls)
        self.assertNotIn("tools", req[2])
        self.assertIn("missing unit", str(req[3]))
        self.assertEqual("repaired", frames[-1]["final_message"])
        self.assertEqual(3, len([f for f in frames if f["type"] == "exec"]))

    async def test_review_off(self):
        req, frames = await self.replay(
            [[("issue", dict(path="sample.txt", requirement="text"))], "draft"],
            review="0",
        )
        self.assertEqual(2, len(req))

    async def test_mcp(self):
        req, frames = await self.replay(
            [
                [("find_app", dict(query="lookup"))],
                [("app", dict(tool="records/lookup", arguments="{}"))],
                "finished",
            ],
            "app",
        )
        self.assertIn("fixture response", str(req[-1]))

    async def test_invalid_parameter(self):
        req, _ = await self.replay(
            [
                {
                    "error": {
                        "message": "unsupported reasoning_effort",
                        "type": "invalid_request_error",
                    }
                },
                "done",
            ]
        )
        self.assertIn("reasoning_effort", req[0])
        self.assertNotIn("reasoning_effort", req[1])

    async def test_cancel(self):
        await self.replay(["stopped"], "cancel")


if __name__ == "__main__":
    unittest.main(verbosity=2)
