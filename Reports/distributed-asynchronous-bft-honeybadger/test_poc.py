"""Unit tests for PhD-Y2: Asynchronous BFT Consensus (HoneyBadgerBFT)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("dist_hb_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestHoneyBadgerBFT(unittest.TestCase):
    def test_aba_resolves_adversarial_split_vote(self) -> None:
        # 50/50 split inputs across honest nodes + adversarial Byzantine equivocation
        res = poc.run_aba_instance(n=7, initial_inputs=[0, 1, 0, 1, 0], epoch=3, instance_id=2, adversarial_split=True)
        self.assertTrue(res.agreed_all_honest)
        self.assertIn(res.decided_value, (0, 1))
        self.assertGreaterEqual(res.rounds, 1)

    def test_acs_outputs_at_least_n_minus_f_proposers(self) -> None:
        res = poc.run_honeybadger_acs(n=10, epoch=2, byzantine_silent=3, adversarial_split=True)
        self.assertGreaterEqual(len(res.accepted_proposers), 7)  # n - f = 7
        self.assertGreater(res.total_unique_txs, 0)


if __name__ == "__main__":
    unittest.main()
