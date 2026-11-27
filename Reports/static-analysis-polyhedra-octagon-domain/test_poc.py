"""Unit tests for Static Analysis (Interval vs. Octagon DBM Domain)."""

from __future__ import annotations

import importlib.util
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


if __name__ == "__main__":
    unittest.main()
