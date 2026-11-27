"""Unit tests for SMT Congruence Closure (QF_EUF)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_euf_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestCongruenceClosure(unittest.TestCase):
    def test_cyclic_function_entailment(self) -> None:
        arena, eqs, fg, a = poc.build_cyclic_chain_instance(5, 3)
        sat_conflict, _ = poc.check_euf_sat(arena, eqs, [(fg, a)])
        self.assertFalse(sat_conflict)
        sat_ok, _ = poc.check_euf_sat(arena, eqs, [])
        self.assertTrue(sat_ok)

    def test_binary_function_congruence_and_sat(self) -> None:
        arena = poc.TermArena()
        a = arena.const("a")
        b = arena.const("b")
        c = arena.const("c")
        g_ac = arena.app("g", (a, c))
        g_bc = arena.app("g", (b, c))
        # Without a=b, g(a,c) != g(b,c) is SAT
        self.assertTrue(poc.check_euf_sat(arena, [], [(g_ac, g_bc)])[0])
        # With a=b, g(a,c) != g(b,c) is UNSAT
        self.assertFalse(poc.check_euf_sat(arena, [(a, b)], [(g_ac, g_bc)])[0])


if __name__ == "__main__":
    unittest.main()
