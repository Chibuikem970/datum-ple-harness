"""Small programmes exercise the scheduler without the benchmark inputs."""

import sys
from pathlib import Path
import unittest
import json
import contextlib
import io

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from sequence import make_pattern, schedule
from verify_export import frame_review


def scenario():
    groups, work, profiles, acts = {}, {}, {}, {}
    for key in ("A", "B"):
        groups[key] = group = {}
        work[key] = dict(level="one", zone=key)
        profiles[key] = dict(lag=2, full=8, area=10, face=5, core=1, lay=2)
        prev = ""
        for op in ("COL", "SCAF", "SHOR", "RBAR", "POUR", "STRK", "SCST"):
            aid = key + "." + op
            group[op] = acts[aid] = dict(
                activity_id=aid,
                duration_days="1",
                predecessors=prev,
                crane_hours="1",
                zone_lift=key,
            )
            prev = aid
    p = dict(
        crew_cap=2,
        crane_shift_hours=2,
        shoring_stock_sf=24,
        scaffold_stock_ft=10,
        laydown_capacity_units=4,
        egress_cores_shored_max=1,
        reshore_stock_fraction=0.4,
        programme_deadline_days=30,
    )
    return dict(
        groups=groups,
        work=work,
        profiles=profiles,
        acts=acts,
        p=p,
        levels={"one": {"index": 1}},
    )


class Calendar(unittest.TestCase):
    def test_strength_and_stock(self):
        d = scenario()
        steps, use = make_pattern(d["groups"]["A"], d["profiles"]["A"], d["p"])
        self.assertEqual(steps["STRK"][0], steps["POUR"][1] + 2)
        self.assertEqual(use[steps["STRK"][1] - 1][2], 10)
        self.assertEqual(use[steps["STRK"][1]][2], 4)
        self.assertEqual(len(use), steps["POUR"][1] + 8)

    def test_shared_egress(self):
        d = scenario()
        result = schedule(d)
        _, starts, peaks, cap = result
        self.assertEqual(schedule(d), result)
        self.assertGreaterEqual(abs(starts["A"] - starts["B"]), 6)
        self.assertEqual(peaks[-1], 1)
        self.assertTrue(all(x <= y for x, y in zip(peaks, cap)))

    def test_too_little_stock(self):
        d = scenario()
        d["p"]["shoring_stock_sf"] = 9
        with self.assertRaisesRegex(ValueError, "no feasible"):
            schedule(d)

    def test_dependency_loop(self):
        d = scenario()
        for a, b in [("A", "B"), ("B", "A")]:
            d["groups"][a]["COL"]["predecessors"] = b + ".SCST"
        with self.assertRaisesRegex(ValueError, "cyclic"):
            schedule(d)

    def test_handoff_checks_peak(self):
        folder = ROOT / "artifacts" / "frame-extension-method"
        if not folder.is_dir():
            self.skipTest("no local frame export")
        (package,) = folder.rglob("submission.zip")
        answer = (folder / "final_message.md").read_text(encoding="utf8")
        report = json.JSONDecoder().raw_decode(answer[answer.index("{") :])[0]
        with contextlib.redirect_stdout(io.StringIO()):
            frame_review(package, answer)
        report["peak"][1] += 0.5
        with self.assertRaisesRegex(ValueError, "resource peak"):
            frame_review(package, json.dumps(report))


if __name__ == "__main__":
    unittest.main()
