"""Unit tests for Master's Year 2: Spanner TrueTime & External Consistency."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("spanner_tt_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestSpannerTrueTime(unittest.TestCase):
    def test_commit_wait_eliminates_all_linearizability_violations(self) -> None:
        naive = poc.simulate_external_consistency(7.0, num_tx_pairs=300, use_commit_wait=False, seed=9)
        tt = poc.simulate_external_consistency(7.0, num_tx_pairs=300, use_commit_wait=True, seed=9)
        self.assertGreater(naive["violations"], 50.0)
        self.assertEqual(tt["violations"], 0.0)
        self.assertAlmostEqual(tt["avg_commit_wait_ms"], 14.0, delta=0.5)

    def test_mvcc_lock_free_snapshot_reads(self) -> None:
        store = poc.MVCCStore()
        store.commit_write("k", "v1", 10.0)
        store.commit_write("k", "v2", 20.0)
        self.assertIsNone(store.snapshot_read("k", 5.0))
        self.assertEqual(store.snapshot_read("k", 15.0), "v1")
        self.assertEqual(store.snapshot_read("k", 25.0), "v2")


if __name__ == "__main__":
    unittest.main()
