"""Unit tests for GKR Layered Circuit Sumcheck Protocol."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("zk_gkr_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestGkrSumcheck(unittest.TestCase):
    def test_mle_agrees_on_boolean_hypercube(self) -> None:
        table = [5, 11, 23, 37, 41, 53, 67, 79]
        for idx, val in enumerate(table):
            bits = poc.int_to_bits(idx, 3)
            self.assertEqual(poc.eval_mle(table, bits), val)

    def test_gkr_completeness_and_soundness(self) -> None:
        rng = random.Random(2026)
        circ = poc.build_benchmark_circuit(depth=3, width=8, rng=rng)
        inputs = [3, 7, 11, 13, 17, 19, 23, 29]
        ok, _, _, elems = poc.gkr_prove_and_verify(circ, inputs, rng, tamper_output=False)
        self.assertTrue(ok)
        self.assertGreater(elems, 0)
        bad_ok, _, _, _ = poc.gkr_prove_and_verify(circ, inputs, rng, tamper_output=True)
        self.assertFalse(bad_ok)


if __name__ == "__main__":
    unittest.main()
