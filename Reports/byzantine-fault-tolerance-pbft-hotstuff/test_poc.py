"""Unit tests for Byzantine Fault Tolerance (PBFT vs. HotStuff)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_bft_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestBftConsensus(unittest.TestCase):
    def test_pbft_and_hotstuff_commit_with_f_faults_and_hotstuff_is_linear(self) -> None:
        ok_p, mp, cp = poc.simulate_pbft_round(16, 5, {11, 12, 13, 14, 15}, view=0, payload="tx1")
        ok_h, mh, ch = poc.simulate_hotstuff_round(16, 5, {11, 12, 13, 14, 15}, view=0, payload="tx1")
        self.assertTrue(ok_p and ok_h)
        self.assertEqual(len(set(cp.values())), 1)
        self.assertEqual(len(set(ch.values())), 1)
        self.assertLess(mh, mp)

    def test_byzantine_equivocation_preserves_safety_and_recovers(self) -> None:
        res = poc.run_view_change_test(n=10, f=3)
        self.assertTrue(res["pbft_equivocation_blocked"])
        self.assertTrue(res["pbft_recovered_after_view_change"])
        self.assertTrue(res["hotstuff_equivocation_blocked"])
        self.assertTrue(res["hotstuff_recovered_after_view_change"])


if __name__ == "__main__":
    unittest.main()
