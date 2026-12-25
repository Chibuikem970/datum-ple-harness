"""Evidence checks at the boundary between a proposed answer and the task disk."""

import json
import re
import shlex
from pathlib import PurePosixPath


def targets(text):
    paths = re.findall(
        r"(?<![\w./-])((?:/[\w.-]+/|(?:/[\w.-]+)*/)?(?:output|submission)/"
        r"[\w./-]+\.(?:zip|ifc|py|docx|xlsx|pdf|csv|json|txt|md))\b",
        text,
        re.I,
    )
    out = []
    for name in paths:
        p = PurePosixPath(name)
        if ".." not in p.parts and name not in out and not name.startswith("/tmp/"):
            out.append(name)
    # A single explicit destination is unambiguous. Examples, intermediate
    # products and alternative paths in longer briefs need human-like reading.
    primary = re.findall(
        r"(?i)(?:deliverable to|submit|self-contained Python script at|save (?:as|to))\s+\x60?([/\w.-]+\.\w+)",
        text,
    )
    chosen = list(dict.fromkeys(x for x in primary if x in out))
    return chosen if len(chosen) == 1 else out if len(out) == 1 else []


def output_folder(text):
    """Only monitor an explicit instruction to put files in a relative folder."""
    match = re.search(
        r"(?i)\b(?:save|place|put|write)\b[^.\n]{0,135}\b(?:files?|deliverables?|answer|memo|report)\b"
        r"[^.\n]{0,80}\b(?:under|in|to|into)\s+(?:the\s+)?[`'\"]?(output|submission)/(?=[`'\"\s,.]|$)",
        text,
    )
    return match[1] if match else None


async def fingerprints(session, paths, folder=None):
    if not paths and not folder:
        return {}
    cmd = """import hashlib,json,pathlib,sys
def describe(n):
 p=pathlib.Path(n)
 if p.is_symlink() or not p.is_file() or not p.stat().st_size: return None
 with p.open('rb') as f:
  h=hashlib.sha256()
  for chunk in iter(lambda:f.read(262144), b''): h.update(chunk)
 return [p.stat().st_size,h.hexdigest()]
names=sys.argv[2:]
if sys.argv[1]:
 root=pathlib.Path(sys.argv[1])
 if root.is_symlink(): raise ValueError("output folder must not be a symlink")
 for p in root.rglob("*"):
  if p.is_file() and not p.is_symlink() and not any(x.startswith(".") or x=="__pycache__" for x in p.parts):
   names.append(str(p))
   if len(names)>128: raise ValueError("too many output files to inspect automatically")
print(json.dumps({n:describe(n) for n in names}))"""
    result = await session.exec(
        shlex.join(["python3", "-c", cmd, folder or "", *paths]), 30
    )
    if result["exit_code"] or result.get("truncated") or result.get("timed_out"):
        raise ValueError("incomplete file inventory")
    return json.loads(result["output"])


async def literal_transfer(bench, text):
    """Direct dispatch for unambiguous, single-line transcription requests."""
    if len(text) > 550:
        return
    filename = re.search(r"file (?:named|called) \x60([\w.-]+\.txt)\x60", text, re.I)
    ending = re.search(
        r"reply with (?:the word )?([\w.-]+?) (?:and |then )stop", text, re.I
    )
    if not filename or not ending:
        return
    literal = re.search(
        r"(?:content|contents) (?:is|are) (?:the |a )?single line:\s*\n([^\n]+)\n", text
    )
    call = re.search(
        r"server \x60([\w.-]+)\x60.*?tool (?:named|called) \x60([\w.-]+)\x60",
        text,
        re.S,
    )
    if literal and not call:
        value = literal[1]
    elif call and "single word" in text and "call it" in text.lower():
        key = call[1] + "/" + call[2]
        await bench.discover(key)
        tool = bench.catalog.get(key)
        if not tool or tool.get("inputSchema", {}).get("required"):
            return
        reply = json.loads(await bench.call("app", {"tool": key, "arguments": "{}"}))
        blocks = reply.get("content", [])
        if reply.get("isError") or len(blocks) != 1 or blocks[0].get("type") != "text":
            return
        value = blocks[0]["text"].strip()
        if not re.fullmatch(r"\S{1,256}", value):
            return
    else:
        return
    await bench.s.write_file(filename[1], value)
    if await bench.s.read_file(filename[1]) == value.encode():
        await bench.s.log(
            "datum exact text transfer verified by rereading " + filename[1]
        )
        return ending[1]
