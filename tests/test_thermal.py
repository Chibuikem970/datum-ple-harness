"""Artificial time series cover rounding, interpolation and fail-closed cases."""

import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from thermal import crossing, evaluate


class ThermalChecks(unittest.TestCase):
    def test_first_crossing_on_nonuniform_grid(self):
        self.assertEqual(
            crossing([0, 2, 10, 15, 20], [20, 25, 45, 29, 34], 30), (4, 2, 0.25)
        )

    def test_end_sample(self):
        self.assertEqual(crossing([0, 1, 2], [0, 1, 1], 1), (1, 1, 1))

    def test_unsupported_inputs(self):
        for t, values in [
            ([0, 1], [0, 2]),
            ([1, 1], [0, 4]),
            ([0, 1], [3, 6]),
            ([1, 2], [0, float("nan")]),
            ([0, 1], [0]),
        ]:
            with self.subTest(t=t, values=values), self.assertRaises(ValueError):
                crossing(t, values, 3)

    def test_contrast_at_same_instant(self):
        rows = [
            dict(time_min=t, T_unexposed_avg_C=a, T_unexposed_max_C=p)
            for t, a, p in [(0, 20, 20), (10, 40, 70), (20, 60, 95)]
        ]
        r = evaluate(rows, 30, 40)
        self.assertEqual(
            (r["point"], r["average"], r["contrast"], r["interval"]), (8, 15, 24, 7)
        )
        self.assertEqual(evaluate(rows, 30, 45)["point"], 9)
        rows[1]["T_unexposed_avg_C"] = 71
        with self.assertRaises(ValueError):
            evaluate(rows, 30, 40)
