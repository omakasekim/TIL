"""Unit tests for Formal Filesystem Crash Refinement PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd5_fs_crash_refinement_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestFilesystemCrashRefinement(unittest.TestCase):
    def test_naive_fs_has_torn_crash_violations(self) -> None:
        res = poc.verify_naive_fs(4)
        self.assertEqual(res["crash_states"], 16)
        # All 16 states except all-old (0000) and all-new (1111) violate atomicity
        self.assertEqual(res["violations"], 14)

    def test_wal_fs_zero_violations_and_double_crash_idempotent(self) -> None:
        res = poc.verify_wal_refined_fs(5)
        self.assertEqual(res["violations"], 0)
        self.assertEqual(res["double_crash_violations"], 0)
        self.assertEqual(res["barriers"], 4)
        self.assertGreater(res["crash_states"], 60)


if __name__ == "__main__":
    unittest.main()
