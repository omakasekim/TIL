"""Unit tests for Lexer, LL(1) Predictive Parser, and LR(0) Shift-Reduce Parser."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("lex_parse_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestLexicalParsing(unittest.TestCase):
    def test_first_follow_and_ll1_parse(self) -> None:
        first, follow = poc.compute_first_follow(poc.LL1_GRAMMAR, "E")
        self.assertEqual(first["F"], {"(", "num"})
        self.assertIn("$", follow["E"])
        table = poc.build_ll1_table(poc.LL1_GRAMMAR, "E")
        toks = poc.tokenize("(12 + 34) * 56")
        steps = poc.parse_ll1(toks, table)
        self.assertGreater(steps, 5)

    def test_ll1_rejects_invalid_syntax(self) -> None:
        table = poc.build_ll1_table(poc.LL1_GRAMMAR, "E")
        with self.assertRaises(SyntaxError):
            poc.parse_ll1(poc.tokenize("12 + * 34"), table)

    def test_lr0_canonical_automaton_accepts_valid_and_rejects_bad(self) -> None:
        states, table = poc.build_lr0_automaton()
        self.assertGreaterEqual(len(states), 8)
        actions = poc.parse_lr0(poc.tokenize("((1 + 2) * (3 + 4))"), table)
        self.assertGreater(actions, 10)
        with self.assertRaises(SyntaxError):
            poc.parse_lr0(poc.tokenize("(1 + )"), table)


if __name__ == "__main__":
    unittest.main()
