"""Read back the embedded campus network, independent of the route constructor."""

import json
import math
import re


def route_check(step, data, stats):
    """Verify the writer's IFC4 subset. This is not a general IFC parser."""
    if not step.rstrip().endswith("END-ISO-10303-21;"):
        raise ValueError("incomplete STEP file")
    raw = re.findall(
        r"IFCPROPERTYSINGLEVALUE\('json',\$,IFCTEXT\('((?:''|[^'])*)'\),\$\);", step
    )
    if len(raw) != 1:
        raise ValueError("ambiguous network payload")
    network = json.loads(raw[0].replace("''", "'"))
    program = {r["id"]: r for r in data["program"]}
    actual = re.findall(r"=IFCBUILDING\('[^']+',\$,'((?:''|[^'])*)',", step)
    if sorted(s.replace("''", "'") for s in actual) != sorted(program):
        raise ValueError("building identifiers disagree with program")
    graph = network["graph"]
    if sorted(graph["nodes"]) != sorted([*program, "GRID"]):
        raise ValueError("invalid graph nodes")

    (source,) = (r["id"] for r in program.values() if r["type"] == "substation")
    feed = next(
        p["point"] for p in data["site"]["utility_entries"] if p["kind"] == "power"
    )
    expected = {("GRID", source): 1}
    expected.update(
        {
            (source, key): r.get("phase", 1)
            for key, r in program.items()
            if r["type"] == "data_hall"
        }
    )
    lines = network["networks"]
    paths = {line["id"]: line for line in lines}
    if len(paths) != len(lines):
        raise ValueError("duplicate route")
    seen = set()
    for edge in graph["edges"]:
        line = paths[edge["via"]]
        pair = edge["u"], edge["v"]
        if line["type"] != "mv_power" or line["id"] in seen or pair not in expected:
            raise ValueError("broken or repeated connection")
        if expected.pop(pair) != line["phase"]:
            raise ValueError("wrong energization phase")
        if pair[0] == "GRID" and math.dist(feed, line["geom"][0]) > 1e-5:
            raise ValueError("grid not connected at survey entry")
        seen.add(line["id"])
    if expected or seen != {r["id"] for r in lines if r["type"] == "mv_power"}:
        raise ValueError("missing feed or orphan cable")
    lengths = {}
    for line in lines:
        pts = line["geom"]
        if len(pts) < 2 or any(
            len(p) != 2 or not all(map(math.isfinite, p)) for p in pts
        ):
            raise ValueError("invalid polyline")
        lengths[line["id"]] = math.fsum(
            math.hypot(x - u, y - v) for (x, y), (u, v) in zip(pts, pts[1:])
        )
        if lengths[line["id"]] <= 0:
            raise ValueError("zero length route")
    (access,) = (r for r in lines if r["type"] == "road")
    metres = lengths[access["id"]]
    if (
        len(lines) != len(seen) + 1
        or access["width_m"] <= 0
        or not math.isclose(metres, stats["road_m"], abs_tol=1e-5)
    ):
        raise ValueError("road geometry mismatch")
    weights = data["objective"]["weights"]
    cost = []
    for phase in (1, 2):
        cable = math.fsum(
            lengths[n] for n in sorted(seen) if paths[n]["phase"] <= phase
        )
        cost.append(
            weights["mv_cable_length"] * cable + weights["road_length"] * metres
        )
    if len(stats["costs"]) != 2 or any(
        not math.isclose(a, b, abs_tol=1e-5) for a, b in zip(cost, stats["costs"])
    ):
        raise ValueError("serialized lengths do not reproduce cost")
    return dict(
        verified_feeds=len(seen),
        cable_m=round(cable, 4),
        road_m=round(metres, 4),
        costs=[round(c, 4) for c in cost],
    )
