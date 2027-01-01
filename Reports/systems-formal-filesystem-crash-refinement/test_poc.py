"""Unit tests for Formal Filesystem Crash Refinement PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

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

    def test_crash_during_recovery_covers_every_subset_of_its_writes(self) -> None:
        for k in (2, 4):
            res = poc.verify_wal_refined_fs(k)
            # Log phase 2^k, commit phase 1 + 2^k, checkpoint phase 3^k, truncate phase 2
            self.assertEqual(res["double_crash_states"], 2 ** (k + 1) + 3**k + 3)

    def test_checker_catches_recovery_that_clears_the_log_too_early(self) -> None:
        good_recover = poc.recover_wal

        def clears_commit_without_barrier(disk: dict[str, str], keys: list[str]) -> dict[str, str]:
            return {**good_recover(disk, keys), "wal:commit": ""}

        with mock.patch.object(poc, "recover_wal", clears_commit_without_barrier):
            res = poc.verify_wal_refined_fs(3)
        self.assertEqual(res["violations"], 0)
        self.assertGreater(res["double_crash_violations"], 0)


if __name__ == "__main__":
    unittest.main()
