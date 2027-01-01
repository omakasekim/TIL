"""Unit tests for PhD-Y2: Asynchronous BFT Consensus (HoneyBadgerBFT)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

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


    def test_adversarial_benchmark_really_contains_split_votes(self) -> None:
        mixed = {}
        original = poc.run_aba_instance

        def recording(**kwargs):
            if kwargs["adversarial_split"] and len(set(kwargs["initial_inputs"])) == 2:
                mixed[kwargs["n"]] = mixed.get(kwargs["n"], 0) + 1
            return original(**kwargs)

        no_chart = lambda **kwargs: None
        with mock.patch.multiple(poc, run_aba_instance=recording, grouped_bar_chart=no_chart, line_chart=no_chart):
            poc.run_benchmarks()
        # One split vote for each of the f Byzantine proposers
        self.assertEqual(mixed, {4: 1, 7: 2, 10: 3, 13: 4})

    def test_only_honest_nodes_are_counted_as_senders(self) -> None:
        clean = poc.run_aba_instance(n=4, initial_inputs=[1] * 4, epoch=1, instance_id=0, faulty=0)
        silent = poc.run_aba_instance(n=4, initial_inputs=[1] * 3, epoch=1, instance_id=0, faulty=1)
        # Unanimous input: BVAL, its echo and AUX, each sent to all n nodes in every round
        self.assertEqual(clean.messages, clean.rounds * 3 * 4 * 4)
        self.assertEqual(silent.messages, silent.rounds * 3 * 3 * 4)
        acs = poc.run_honeybadger_acs(n=4, epoch=1, byzantine_silent=1)
        self.assertEqual(acs.rbc_messages, 3 * (4 + 2 * 3 * 4))


if __name__ == "__main__":
    unittest.main()
