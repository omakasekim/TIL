"""Unit tests for Program Synthesis (CEGIS + SyGuS Observational Equivalence)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_cegis_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestCegisSygus(unittest.TestCase):
    def test_synthesizes_clear_lsb_bitvector_hack(self) -> None:
        dom = [(x,) for x in range(0, 32)]
        prog, rounds, _ = poc.cegis_synthesize(
            lambda e: e[0] & (e[0] - 1),
            dom,
            terminals=["x", "1"],
            binary_ops=["-", "&", "|", "^"],
            max_height=2,
            use_oe_pruning=True,
        )
        self.assertIsNotNone(prog)
        assert prog is not None
        self.assertGreaterEqual(rounds, 1)
        for inp in dom:
            self.assertEqual(poc.eval_expr(prog, inp), inp[0] & (inp[0] - 1))

    def test_synthesizes_max2_with_ite(self) -> None:
        dom = [(x, y) for x in range(-4, 5) for y in range(-4, 5)]
        prog, _, asts_oe = poc.cegis_synthesize(
            lambda e: max(e[0], e[1]),
            dom,
            terminals=["x", "y"],
            binary_ops=["-"],
            allow_ite=True,
            max_height=2,
            use_oe_pruning=True,
        )
        self.assertIsNotNone(prog)
        assert prog is not None
        for inp in dom:
            self.assertEqual(poc.eval_expr(prog, inp), max(inp[0], inp[1]))
        _, _, asts_naive = poc.cegis_synthesize(
            lambda e: max(e[0], e[1]),
            dom,
            terminals=["x", "y"],
            binary_ops=["-"],
            allow_ite=True,
            max_height=2,
            use_oe_pruning=False,
        )
        self.assertLessEqual(asts_oe, asts_naive)


if __name__ == "__main__":
    unittest.main()
