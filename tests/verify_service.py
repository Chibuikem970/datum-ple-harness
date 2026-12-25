"""Offline service check. Run from a trusted checkout with the PLE kit on PYTHONPATH."""

import asyncio
import base64
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
from http.client import HTTPConnection
from urllib.parse import urlsplit
from websockets.asyncio.client import connect
from kit import check, protocol


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def exercise(address, instruction, expected, servers, app_port):
    async with connect(address, proxy=None) as ws, asyncio.timeout(25):
        await ws.send(
            json.dumps(
                protocol.task_message(
                    session="offline",
                    instruction=instruction,
                    workdir="/app",
                    agent_timeout_sec=60,
                    mcp_servers=servers,
                )
            )
        )
        with tempfile.TemporaryDirectory() as folder:
            actions = []
            while True:
                frame = protocol.parse_frame(await ws.recv())
                kind = frame["type"]
                if kind == "log":
                    continue
                if kind == "done":
                    assert frame["final_message"].strip() == "done", frame
                    assert {
                        p.name: p.read_bytes() for p in Path(folder).iterdir()
                    } == expected
                    assert "read_file" in actions and (not servers or "http" in actions)
                    print("PASS", list(expected), actions, "done")
                    return
                protocol.check_request(frame)
                actions.append(kind)
                result = dict(type="result", id=frame["id"], ok=True)
                if kind == "http":
                    assert servers and frame["url"] == servers[0]["url"]
                    client = HTTPConnection("127.0.0.1", app_port, timeout=3)
                    client.request(
                        frame["method"],
                        urlsplit(frame["url"]).path,
                        body=base64.b64decode(frame["body_b64"]),
                        headers=frame["headers"],
                    )
                    raw = client.getresponse()
                    result.update(
                        status=raw.status,
                        headers=dict(raw.getheaders()),
                        body_b64=base64.b64encode(raw.read()).decode(),
                        truncated=False,
                    )
                    client.close()
                elif kind in ("read_file", "write_file"):
                    assert frame["path"] in expected
                    p = Path(folder) / frame["path"]
                    if kind == "write_file":
                        p.write_bytes(base64.b64decode(frame["content_b64"]))
                    else:
                        result.update(
                            content_b64=base64.b64encode(p.read_bytes()).decode(),
                            truncated=False,
                        )
                    result.update(size=p.stat().st_size)
                else:
                    raise ValueError("Unexpected request: " + kind)
                await ws.send(json.dumps(result))


async def main():
    p, mp = port(), port()
    while mp == p:
        mp = port()
    env = dict(
        PATH=os.environ["PATH"],
        PYTHONDONTWRITEBYTECODE="1",
        PORT=str(p),
        MODEL_NAME="offline",
        MODEL_BASE_URL="http://127.0.0.1:1/v1",
        MODEL_API_KEY="offline",
    )
    jobs = []
    try:
        for command in (["serve.py"], ["-c", check.MCP_STUB, str(mp)]):
            jobs.append(
                await asyncio.create_subprocess_exec(
                    sys.executable, *command, stdout=asyncio.subprocess.PIPE, env=env
                )
            )
        first = (await asyncio.wait_for(jobs[0].stdout.readline(), 20)).decode().strip()
        assert first == "listening on " + str(p), first
        word = (await asyncio.wait_for(jobs[1].stdout.readline(), 10)).strip()
        assert word
        address = "ws://127.0.0.1:" + str(p)
        await exercise(address, check.SMOKE, {"hello.txt": b"HELLO"}, [], mp)
        await exercise(
            address,
            check.MCP_TASK,
            {"mcp.txt": word},
            [{**check.MCP_SERVERS[0], "url": f"http://127.0.0.1:{mp}/mcp/"}],
            mp,
        )
    finally:
        for job in jobs:
            if job.returncode is None:
                job.terminate()
            await job.wait()


if __name__ == "__main__":
    asyncio.run(main())
