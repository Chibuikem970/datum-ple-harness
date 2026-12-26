"""Measure search effort on an authorized local project directory, without a model.

The comparison uses fresh schedules from the issued documents, never a saved
solution or verifier. It does not write or export a submission.
"""

import argparse
import csv
from pathlib import Path
import sys
import math

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sequence import read_project, schedule


def compare(project, budgets):
    data = read_project(project)
    for n in budgets:
        if n < 1:
            raise ValueError("the number of candidate orders must be positive")
        patterns, starts, peak, limits = schedule(data, attempts=n)
        finish = {
            k: day + max(b for a, b in patterns[k][0].values())
            for k, day in starts.items()
        }
        slots = {
            data["groups"][k][op]["activity_id"]: (starts[k] + a, starts[k] + b)
            for k in starts
            for op, (a, b) in patterns[k][0].items()
        }
        if set(slots) != set(data["acts"]):
            raise ValueError("incomplete activity list")
        for key, row in data["acts"].items():
            start, end = slots[key]
            if end - start != int(row["duration_days"]) or any(
                slots[p][1] > start for p in row["predecessors"].split(";") if p
            ):
                raise ValueError("invalid activity timing")
        if not all(
            math.isfinite(x) and 0 <= x <= cap + 1e-7 for x, cap in zip(peak, limits)
        ):
            raise ValueError("resource constraint violated")
        total = sum(b - min(starts.values()) for b in finish.values())
        yield [
            n,
            len(slots),
            len(finish),
            max(finish.values()),
            total,
            round(total * data["p"]["programme_day_cost_units"], 3),
            round(peak[1], 3),
            round(peak[2], 3),
        ]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "project", type=Path, help="Directory containing the issued project schedules"
    )
    parser.add_argument("--orders", type=int, nargs="+", default=[1, 8, 25, 100, 500])
    args = parser.parse_args()
    w = csv.writer(sys.stdout, lineterminator="\n")
    w.writerow(
        [
            "orders",
            "activities",
            "lifts",
            "finish_day",
            "sum_finish_days",
            "time_cost_units",
            "peak_crane_h",
            "peak_shoring_sf",
        ]
    )
    w.writerows(compare(args.project, args.orders))
