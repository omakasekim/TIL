"""Unit tests for PhD-Y2: Multilinear Sumcheck Protocol."""

from __future__ import annotations

import hashlib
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

    def test_polynomial_cannot_be_chosen_after_the_challenges(self) -> None:
        # Build the rounds for the false sum 123 first, then take the constant polynomial that
        # fits the final evaluation.
        false_sum = 123

        def forgery_accepted(transcript: bytes) -> bool:
            g1 = [20, false_sum - 40]
            r1, state = poc._fs_challenge(transcript, g1)
            g2 = [30, (poc.eval_poly_horner(g1, r1) - 60) % poc.P]
            r2, _ = poc._fs_challenge(state, g2)
            constant = poc.eval_poly_horner(g2, r2)
            self.assertNotEqual(4 * constant % poc.P, false_sum)
            proof = poc.SumcheckProof(false_sum, [g1, g2], [], 0, 0)
            return poc.sumcheck_verify([[constant] * 4], num_vars=2, proof=proof)[0]

        # Works against a transcript that holds only the sizes and the sum
        self.assertFalse(forgery_accepted(hashlib.sha256(f"sumcheck-v2-d1-{false_sum}".encode()).digest()))
        self.assertFalse(forgery_accepted(poc._start_transcript([[0, 0, 0, 0]], 2, false_sum)))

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
