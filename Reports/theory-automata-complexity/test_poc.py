"""Unit tests for Year 3-4 Module 04: Automata & Complexity."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y34_04_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestYear34Theory(unittest.TestCase):
    def test_hopcroft_minimizes_mod3_dfa_to_3_states(self) -> None:
        raw = poc.build_redundant_mod3_dfa(clones=4)
        minimal = poc.hopcroft_minimize(raw)
        self.assertEqual(len(minimal.states), 3)
        for v in range(1, 64):
            self.assertEqual(minimal.accepts(bin(v)[2:]), v % 3 == 0)

    def test_2sat_sat_and_unsat(self) -> None:
        self.assertTrue(poc.solve_2sat(2, [(1, 2), (-1, 2)]))
        self.assertFalse(poc.solve_2sat(1, [(1, 1), (-1, -1)]))

    def test_3sat_dpll_correctness(self) -> None:
        sat, _ = poc.solve_3sat_dpll(3, [[1, 2, 3], [-1, 2, 3], [1, -2, 3]])
        self.assertTrue(sat)
        unsat, _ = poc.solve_3sat_dpll(1, [[1, 1, 1], [-1, -1, -1]])
        self.assertFalse(unsat)


if __name__ == "__main__":
    unittest.main()
