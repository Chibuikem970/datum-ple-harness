"""A standard-library, read-only review of the files in this checkout.

Run python verify_export.py from the repo. No imports of the agent, external
model, private project files or network are needed. This checks consistency
with the manifest and the closing message, not the official task constraints.
"""

from pathlib import Path
import hashlib
import json
import math
import re
import sys

from audit import inspect


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_file(path, expected):
    require(
        path.is_file() and not path.is_symlink(), f"missing or linked file {path.name}"
    )
    raw = path.read_bytes()
    digest = hashlib.sha1(b"blob %d\x00" % len(raw) + raw).hexdigest()
    require(digest == expected, f"content differs from export for {path.name}")
    errors = inspect(str(path))["errors"]
    require(not errors, f"cannot reopen {path.name} – {errors}")


def site_review(step, answer):
    """Measure each polyline in the IFC. Apply the documented development weights."""
    require(step.rstrip().endswith("END-ISO-10303-21;"), "incomplete IFC")
    names = re.findall(r"=IFCBUILDING\('[^']+',\$,'([^']+)'", step)
    (block,) = re.findall(
        r"IFCPROPERTYSINGLEVALUE\('json',\$,IFCTEXT\('((?:''|[^'])*)'\),\$\);", step
    )
    networks = json.loads(block.replace("''", "'"))
    graph = networks["graph"]
    require(
        sorted(graph["nodes"]) == sorted(names + ["GRID"]),
        "building list differs from network",
    )
    lines = networks["networks"]
    ids = {line["id"] for line in lines}
    require(len(ids) == len(lines), "duplicated route ID")
    lengths = {}
    for route in lines:
        pts = route["geom"]
        require(len(pts) >= 2 and all(len(p) == 2 for p in pts), "malformed polyline")
        total = math.fsum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
        require(math.isfinite(total) and total > 0, "invalid route length")
        lengths[route["id"]] = total
    cables = {r["id"]: r["phase"] for r in lines if r["type"] == "mv_power"}
    (road,) = [lengths[r["id"]] for r in lines if r["type"] == "road"]
    require(
        sorted(e["via"] for e in graph["edges"]) == sorted(cables),
        "feed references differ",
    )
    require(
        len(cables) + 1 == len(lines) and all(p in (1, 2) for p in cables.values()),
        "unexpected routes",
    )
    stats = json.JSONDecoder().raw_decode(answer[answer.index("{") :])[0]
    require(math.isclose(road, stats["road_m"], abs_tol=1e-5), "road length differs")
    print(f"  IFC    {len(names)} structures, {len(cables)} power feeds")
    for phase in [1, 2]:
        cable = math.fsum(lengths[k] for k, p in cables.items() if p <= phase)
        total = cable + 0.3 * road
        require(
            math.isclose(total, stats["costs"][phase - 1], abs_tol=1e-5),
            f"phase {phase} cost differs",
        )
        print(
            f"  Phase {phase}    {cable:.2f} m of cable + 0.3 × {road:.2f} m of road = {total:.2f} weighted m"
        )


def review(base):
    meta = json.loads((base / "manifest.json").read_text())
    tasks = meta["tasks"]
    require(tasks, "no exported tasks")
    require(
        set(tasks) == {p.name for p in base.iterdir() if p.is_dir()},
        "task folders differ",
    )
    for title, item in tasks.items():
        folder = base / title
        print(title)
        require(item["final_message"], "expected a final message")
        check_file(folder / "final_message.md", item["final_message"])
        answer = (folder / "final_message.md").read_text(encoding="utf8")
        files = folder / "files"
        paths = {
            p.relative_to(files).as_posix(): p for p in files.rglob("*") if p.is_file()
        }
        require(paths and set(paths) == set(item["files"]), "deliverable list differs")
        for key, path in paths.items():
            check_file(path, item["files"][key])
            print("  Verified", path.name)
            if path.suffix.lower() == ".ifc":
                site_review(path.read_text(), answer)
    print(f"PASS    {len(tasks)} task export(s) match the local manifest.")
    print("This is an integrity check. Scoring requires the PLE evaluator.")


if __name__ == "__main__":
    try:
        review(Path(__file__).resolve().parent / "artifacts")
    except Exception as exc:
        sys.exit(f"FAIL    {type(exc).__name__} {exc}")
