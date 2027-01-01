"""Unit tests for Static Analysis (Interval vs. Octagon DBM Domain)."""

from __future__ import annotations

import importlib.util
import itertools
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_oct_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestOctagonDomain(unittest.TestCase):
    def test_octagon_proves_all_relational_invariants_interval_misses(self) -> None:
        suite = poc.run_relational_verification_suite()
        for name, res in suite.items():
            self.assertTrue(res["octagon_proved"], f"Octagon failed on {name}")
        self.assertFalse(suite["lockstep_diff_i_eq_j"]["interval_proved"])
        self.assertFalse(suite["conservation_i_plus_j_le_20"]["interval_proved"])

    def test_octagon_transitive_difference_closure(self) -> None:
        oc = poc.OctagonState(3)
        oc.assume_diff_le(0, 1, 2)  # x - y <= 2
        oc.assume_diff_le(1, 2, 3)  # y - z <= 3
        self.assertTrue(oc.can_prove_diff_le(0, 2, 5))
        self.assertFalse(oc.can_prove_diff_le(0, 2, 4))

    def test_closure_cost_is_cubic_on_a_full_dbm(self) -> None:
        scaling = poc.run_benchmark_and_charts()["scaling_ops"]
        for n in (2, 4, 6, 8, 10):
            self.assertEqual(scaling[f"n={n}"]["octagon_closure_ops"], (2 * n) ** 3)

    def test_closure_gives_the_exact_integer_bounds(self) -> None:
        rng = random.Random(4)
        box = list(itertools.product(range(-3, 4), repeat=2))

        def signed(point: tuple[int, ...], idx: int) -> int:
            return -point[idx // 2] if idx % 2 else point[idx // 2]

        for _ in range(150):
            oc = poc.OctagonState(2)
            points = box
            for v in range(2):
                oc.assume_le_const(v, 3)
                oc.assume_ge_const(v, -3)
            for _ in range(3):
                a, b = rng.sample(range(4), 2)
                c = rng.randint(-4, 5)
                oc.add_constraint(a, b, c)
                points = [p for p in points if signed(p, b) - signed(p, a) <= c]
            oc.close()
            if not points:
                continue
            top = max(p[0] - p[1] for p in points)
            self.assertTrue(oc.can_prove_diff_le(0, 1, top))
            self.assertFalse(oc.can_prove_diff_le(0, 1, top - 1))
            top = max(p[0] + p[1] for p in points)
            self.assertTrue(oc.can_prove_sum_le(0, 1, top))
            self.assertFalse(oc.can_prove_sum_le(0, 1, top - 1))


if __name__ == "__main__":
    unittest.main()
