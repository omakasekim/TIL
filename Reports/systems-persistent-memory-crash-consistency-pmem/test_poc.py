"""Unit tests for Persistent Memory (PMEM) Crash Consistency PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_pmem_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestPMEMCrashConsistency(unittest.TestCase):
    def test_strict_undo_log_achieves_zero_corruption_while_naive_corrupts(self) -> None:
        r_naive = poc.check_crash_consistency("naive_inplace", samples_per_point=30, seed=7)
        r_nofence = poc.check_crash_consistency("clwb_no_sfence", samples_per_point=30, seed=7)
        r_strict = poc.check_crash_consistency("undo_log_clwb_sfence", samples_per_point=30, seed=7)

        self.assertGreater(r_naive["corrupted_states"], 0)
        self.assertGreater(r_nofence["corrupted_states"], 0)
        self.assertEqual(r_strict["corrupted_states"], 0)
        self.assertEqual(r_strict["corruption_rate_pct"], 0.0)


if __name__ == "__main__":
    unittest.main()
