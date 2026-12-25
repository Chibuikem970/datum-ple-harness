"""Compare close decisions on identical synthetic files. Run against a trusted checkout."""

import asyncio
import io
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
import zipfile

if len(sys.argv) != 2:
    raise SystemExit("Usage: python tests/compare.py path-to-trusted-harness")
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
from harness import Driver, shrink, system, user
from test_delivery import FakeSession, reply


def package(**members):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for path, data in members.items():
            z.writestr(path, data)
    return buf.getvalue()


def cases():
    # (name, text of brief, registered target, initial bytes, new bytes, expected acceptance)
    script = "Save to output/design.py"
    other = "Prepare the deliverable and report the result."
    folder = (
        "Save the files that make up your answer under `output/` in this workspace."
    )
    yield "absent target", script, "output/design.py", None, None, False
    yield (
        "unchanged starter",
        script,
        "output/design.py",
        b"# sample",
        b"# sample",
        False,
    )
    yield "invalid source", script, "output/design.py", b"# sample", b"return 2", False
    yield "missing late file", other, "design.pdf", None, None, False
    yield "truncated PDF", other, "design.pdf", None, b"%PDF-1.6", False
    yield (
        "missing ZIP member",
        other,
        "out.zip",
        None,
        package(**{"note.txt": "test"}),
        False,
    )
    yield (
        "duplicate JSON key",
        other,
        "out.zip",
        None,
        package(**{"index.json": '{"a":1,"a":2}'}),
        False,
    )
    yield "folder only, no work", folder, "output/t.txt", b"old", None, False
    yield "folder only, invalid", folder, "output/t.json", None, b"{", False
    yield (
        "valid Python",
        script,
        "output/design.py",
        b"# sample",
        b"print('answer')",
        True,
    )
    yield (
        "valid archive",
        other,
        "out.zip",
        None,
        package(**{"index.json": '{"a":2}'}),
        True,
    )
    yield "valid folder", folder, "output/t.json", None, b"{}", True
    yield "valid negative finding", other, "report.txt", None, b"Fails by 10 mm.", True


async def run():
    correct = valid = blocked = 0
    for label, brief, path, initial, current, expected in cases():
        with tempfile.TemporaryDirectory() as tmp:
            s = FakeSession(tmp)
            s.instruction = brief
            dst = Path(tmp) / path
            dst.parent.mkdir(parents=True, exist_ok=True)
            if initial is not None:
                dst.write_bytes(initial)
            with patch.dict(os.environ, {"MODEL_NAME": "offline", "DATUM_REVIEW": "0"}):
                d = Driver(s, None)
            sent = False

            async def ask(*args, **kw):
                nonlocal sent
                d.calls += 1
                if not sent:
                    sent = True
                    if current is not None:
                        dst.write_bytes(current)
                    if "under" in brief:
                        return reply(
                            actions=[
                                (
                                    "note",
                                    dict(key="pass", value="performed fixture action"),
                                )
                            ]
                        )
                    return reply(
                        actions=[
                            (
                                "issue",
                                dict(
                                    path=path,
                                    requirement="fixture",
                                    members="index.json"
                                    if path.endswith(".zip")
                                    else "",
                                ),
                            )
                        ]
                    )
                return reply("done")

            d.ask = ask
            result = await d.run()
            accepted = result == "done"
            print(
                f"{label:25} {'accept' if accepted else 'hold':8} {'correct' if accepted == expected else 'wrong'}"
            )
            correct += int(accepted == expected)
            valid += int(accepted and expected)
            blocked += int(not accepted and not expected)
    print(
        "invalid held",
        blocked,
        "/9  valid accepted",
        valid,
        "/4  correct",
        correct,
        "/13",
    )
    for n in (40000, 400000, 3900000):
        msg = [
            system("s"),
            user("brief"),
            dict(role="assistant", tool_calls=[dict(id="draw")]),
            dict(role="tool", tool_call_id="draw", content="Attached"),
            user([dict(type="image_url", image_url={"url": "x" * n})]),
        ]
        print("visual payload", n, "retained", shrink(msg, d.b)[-1] == msg[-1])


if __name__ == "__main__":
    asyncio.run(run())
