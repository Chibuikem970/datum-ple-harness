"""Rebuild the figure from a verified six-file frame package, without plotting dependencies."""

import argparse
from collections import defaultdict
import csv
from html import escape
import io
import math
from pathlib import Path
import zipfile


def draw(path):
    with zipfile.ZipFile(path) as z:

        def read(name):
            return list(
                csv.DictReader(io.StringIO(z.read(name + ".csv").decode("utf8")))
            )

        occupancy = read("occupancy_report")
        sequence = read("construction_sequence")
        limits = {r["requirement"]: r["value"] for r in read("constraint_register")}
    limit = float(limits["crane_shift_hours"])
    zones = sorted({r["zone"] for r in occupancy})
    levels = sorted({r["level"] for r in occupancy})
    hues = ["#007766", "#29699B", "#6B4E97"]
    if len(levels) != 3 or len(zones) > 16:
        raise ValueError("This chart is for three levels and up to sixteen zones.")
    end = max(int(r["finish_day"]) for r in sequence)
    axis = math.ceil(end / 20) * 20
    daily = defaultdict(float)
    for r in sequence:
        for i in range(int(r["start_day"]), int(r["finish_day"])):
            daily[i] += float(r["crane_hours"]) / int(r["duration_days"])
    peak = max(daily, key=daily.get)
    w = 1290 / axis

    def x(day):
        return 150 + day * w

    top = 201
    baseline = top + len(zones) * 31
    bottom = baseline + 299
    navy = "#102F46"
    grey = "#4D6677"
    s = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1510" height="{bottom + 77}" viewBox="0 0 1510 {bottom + 77}" role="img">',
        f"<title>Occupancy by level and daily crane usage for {len(occupancy)} lifts</title>",
        f"<desc>The last scheduled activity finishes on day {end}. Peak crane use is {daily[peak]:.3f} hours on day {peak}.</desc>",
        '<g font-family="Arial, Helvetica, sans-serif">',
    ]

    def box(x, y, a, b, color, r=0):
        s.append(
            f'<rect x="{x:.2f}" y="{y:.2f}" width="{a:.2f}" height="{b:.2f}" rx="{r}" fill="{color}"/>'
        )

    def label(x, y, t, n=19, c=navy, b=400, anchor="start"):
        s.append(
            f'<text x="{x:.1f}" y="{y:.1f}" fill="{c}" font-weight="{b}" font-size="{n}" text-anchor="{anchor}">{escape(str(t))}</text>'
        )

    box(0, 0, 1510, bottom + 77, "#FFFFFF")
    box(0, 0, 1510, 9, hues[0])
    label(57, 60, "DATUM    /    FRAME EXTENSION", 22, hues[0], 700)
    label(1440, 60, "SCHEDULE REVIEW", 21, grey, 700, "end")
    label(
        55, 122, f"{len(sequence)} activities across {len(zones)} zones", 46, navy, 700
    )
    label(
        57,
        171,
        "Each bar runs from the first activity to the end of scaffold removal.",
        23,
        grey,
    )
    for i, lev in enumerate(levels):
        box(1050 + i * 133, 151, 23, 20, hues[i], 3)
        label(1081 + i * 133, 169, "Level " + lev.lstrip("L"), 20, navy, 700)
    for i, key in enumerate(zones):
        y = top + i * 31
        if not i % 2:
            box(52, y, 1390, 31, "#F1F6F8", 3)
        label(66, y + 22, key, 17, navy, 700)
    for tick in range(0, axis + 1, 20):
        box(x(tick), top, 1, baseline - top, "#C6DAE1")
        label(x(tick), baseline + 28, tick, 18, grey, 400, "middle")
    for r in occupancy:
        start = int(r["occupied_from_day"])
        finish = int(r["occupied_to_day"])
        y = top + zones.index(r["zone"]) * 31
        box(
            x(start), y + 5, w * (finish - start), 21, hues[levels.index(r["level"])], 3
        )
        label(x((start + finish) / 2), y + 21, r["level"], 15, "white", 700, "middle")
    label(56, baseline + 29, "DAY", 16, grey, 700)
    label(55, baseline + 92, "Crane hours by day", 32, navy, 700)
    label(
        1440,
        baseline + 91,
        f"Peak on day {peak}    /    {daily[peak]:.3f} of {limit:g} hours",
        25,
        "#A04422",
        700,
        "end",
    )
    scale = 164 / max(limit, daily[peak])
    for h in (0, limit / 2, limit):
        y = bottom - h * scale
        box(150, y, 1290, 2, "#B34F29" if h == limit else "#C6DAE1")
        label(124, y + 6, f"{h:g} h", 18, grey, 400, "end")
    for day, hours in daily.items():
        box(
            x(day),
            bottom - hours * scale,
            w * 0.82,
            hours * scale,
            "#B34F29" if day == peak else "#25688D",
        )
    for tick in range(0, axis + 1, 20):
        label(x(tick), bottom + 32, tick, 18, grey, 400, "middle")
    label(56, bottom + 32, "DAY", 16, grey, 700)
    return "\n".join(s + ["</g></svg>"]) + "\n"


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    args = cli.parse_args()
    print(draw(args.archive), end="")
