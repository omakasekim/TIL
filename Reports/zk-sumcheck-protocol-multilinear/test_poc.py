"""Unit tests for PhD-Y2: Multilinear Sumcheck Protocol."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("zk_sumcheck_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestSumcheckProtocol(unittest.TestCase):
    def test_honest_prover_passes_degree_1_2_3(self) -> None:
        rng = random.Random(7)
        v = 5
        size = 1 << v
        polys = [[rng.randrange(1, poc.P) for _ in range(size)] for _ in range(3)]
        for d in (1, 2, 3):
            proof = poc.sumcheck_prove(polys[:d], num_vars=v)
            ok, _ = poc.sumcheck_verify(polys[:d], num_vars=v, proof=proof)
            self.assertTrue(ok)
            self.assertEqual(len(proof.round_polys), v)

    def test_dishonest_claimed_sum_rejected(self) -> None:
        rng = random.Random(11)
        v = 5
        p1 = [rng.randrange(1, poc.P) for _ in range(1 << v)]
        p2 = [rng.randrange(1, poc.P) for _ in range(1 << v)]
        honest = poc.sumcheck_prove([p1, p2], num_vars=v)
        dishonest = poc.sumcheck_prove([p1, p2], num_vars=v, tamper_sum=honest.claimed_sum + 1)
        ok, _ = poc.sumcheck_verify([p1, p2], num_vars=v, proof=dishonest)
        self.assertFalse(ok)

    def test_tampered_round_poly_rejected(self) -> None:
        rng = random.Random(19)
        v = 4
        p1 = [rng.randrange(1, poc.P) for _ in range(1 << v)]
        proof = poc.sumcheck_prove([p1], num_vars=v)
        proof.round_polys[2][0] = (proof.round_polys[2][0] + 5) % poc.P
        ok, _ = poc.sumcheck_verify([p1], num_vars=v, proof=proof)
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
