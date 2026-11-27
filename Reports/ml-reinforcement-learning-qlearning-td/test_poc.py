"""Unit tests for Masters-Y1 Module 18: RL (SARSA, Q-Learning & Expected SARSA)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("m18_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestRLCliffWalking(unittest.TestCase):
    def test_q_learning_finds_optimal_13_step_greedy_path(self) -> None:
        _, q = poc.train_td("q_learning", episodes=400, alpha=0.5, eps=0.1, seed=0)
        self.assertEqual(poc.eval_greedy_policy(q), -13.0)

    def test_expected_sarsa_beats_q_learning_online_return(self) -> None:
        q_rets, _ = poc.train_td("q_learning", episodes=400, alpha=0.5, eps=0.1, seed=3)
        es_rets, _ = poc.train_td("expected_sarsa", episodes=400, alpha=0.5, eps=0.1, seed=3)
        q_late = sum(q_rets[250:]) / 150.0
        es_late = sum(es_rets[250:]) / 150.0
        self.assertGreater(es_late, q_late)

    def test_cliff_step_resets_to_start_with_minus_100(self) -> None:
        nxt, rew, done = poc.step_env((3, 0), 3)  # Right into cliff (3, 1)
        self.assertEqual(nxt, poc.START)
        self.assertEqual(rew, -100.0)
        self.assertFalse(done)


if __name__ == "__main__":
    unittest.main()
