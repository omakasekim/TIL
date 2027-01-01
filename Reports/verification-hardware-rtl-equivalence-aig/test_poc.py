"""Unit tests for Hardware RTL Formal Equivalence Checking (AIG Miter + SAT)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("verif_rtl_aig_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestRtlAigEquivalence(unittest.TestCase):
    def test_rca_and_cla_formally_equivalent(self) -> None:
        for w in (2, 3, 4):
            res = poc.check_rtl_equivalence(w, inject_bug=False)
            self.assertTrue(res["equivalent"])
            self.assertIsNone(res["counterexample"])
            self.assertGreater(res["strash_hits"], 0)

    def test_injected_rtl_bug_produces_concrete_counterexample(self) -> None:
        res = poc.check_rtl_equivalence(4, inject_bug=True)
        self.assertFalse(res["equivalent"])
        self.assertIsNotNone(res["counterexample"])

    @staticmethod
    def _evaluate(aig: poc.AIGManager, inputs: list[int], width: int, a: int, b: int, outputs: list[int]) -> int:
        """Simulate the netlist on one input pair and return the output bits as an integer."""
        value = {0: 0}
        for i in range(width):
            value[inputs[i] >> 1] = (a >> i) & 1
            value[inputs[width + i] >> 1] = (b >> i) & 1
        for var, (la, lb) in aig.and_nodes.items():
            value[var] = (value[la >> 1] ^ (la & 1)) & (value[lb >> 1] ^ (lb & 1))
        return sum((value[lit >> 1] ^ (lit & 1)) << i for i, lit in enumerate(outputs))

    def test_adders_and_injected_bug_by_exhaustive_simulation(self) -> None:
        # Without the MSB generate term the adder is wrong exactly when both MSBs are 1.
        for width in (1, 2, 3, 4):
            aig = poc.AIGManager()
            inputs = [aig.new_var() for _ in range(2 * width)]
            a_bits, b_bits = inputs[:width], inputs[width:]
            rca = poc.build_rca(aig, a_bits, b_bits)
            cla = poc.build_cla(aig, a_bits, b_bits)
            bugged = poc.build_cla(aig, a_bits, b_bits, inject_bug=True)
            for a in range(1 << width):
                for b in range(1 << width):
                    self.assertEqual(self._evaluate(aig, inputs, width, a, b, rca), a + b)
                    self.assertEqual(self._evaluate(aig, inputs, width, a, b, cla), a + b)
                    both_msb = (a >> (width - 1)) & (b >> (width - 1)) & 1
                    wrong = self._evaluate(aig, inputs, width, a, b, bugged) != a + b
                    self.assertEqual(wrong, both_msb == 1, (width, a, b))

    def test_cnf_covers_only_the_cone_of_influence(self) -> None:
        aig = poc.AIGManager()
        x, y, z = aig.new_var(), aig.new_var(), aig.new_var()
        target = aig.mk_and(x, y)
        aig.mk_and(y, z)  # not part of the target
        _, clauses = aig.to_tseitin_cnf(target)
        # constant-0 clause, three clauses for the single AND gate, one target clause
        self.assertEqual(len(clauses), 5)


if __name__ == "__main__":
    unittest.main()
