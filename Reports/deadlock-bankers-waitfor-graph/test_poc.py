"""Unit tests for Deadlock Avoidance (Banker's) & Detection (Wait-For Graph)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("deadlock_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestDeadlockAlgorithms(unittest.TestCase):
    def test_bankers_classic_safe_and_unsafe(self) -> None:
        # Classic 5-process, 3-resource safe state
        state = poc.BankersState(
            available=[3, 3, 2],
            maximum=[[7, 5, 3], [3, 2, 2], [9, 0, 2], [2, 2, 2], [4, 3, 3]],
            allocation=[[0, 1, 0], [2, 0, 0], [3, 0, 2], [2, 1, 1], [0, 0, 2]],
        )
        seq = state.find_safe_sequence()
        self.assertIsNotNone(seq)
        assert seq is not None
        self.assertEqual(len(seq), 5)
        # P1 requesting [1, 0, 2] is safe
        self.assertTrue(state.try_request(1, [1, 0, 2]))
        # P0 requesting [0, 2, 0] after P1's grant is unsafe
        self.assertFalse(state.try_request(0, [0, 2, 0]))

    def test_wfg_cycle_detection_and_victim_recovery(self) -> None:
        wfg = poc.WaitForGraph()
        wfg.add_wait(1, 2)
        wfg.add_wait(2, 3)
        wfg.add_wait(3, 1)
        cycle = wfg.find_cycle()
        self.assertIsNotNone(cycle)
        assert cycle is not None
        self.assertEqual(set(cycle), {1, 2, 3})
        wfg.remove_process(1)
        self.assertIsNone(wfg.find_cycle())

    def test_wfg_acyclic_returns_none(self) -> None:
        wfg = poc.WaitForGraph()
        wfg.add_wait(1, 2)
        wfg.add_wait(2, 3)
        self.assertIsNone(wfg.find_cycle())


if __name__ == "__main__":
    unittest.main()
