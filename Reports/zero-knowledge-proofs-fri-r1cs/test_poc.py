"""Unit tests for PhD Module 02: Zero-Knowledge Proofs (R1CS, Schnorr, FRI)."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path
from unittest import mock

_SPEC = importlib.util.spec_from_file_location("phd_02_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestPhdZkProofs(unittest.TestCase):
    def test_r1cs_accepts_x3_rejects_x4(self) -> None:
        self.assertTrue(poc.verify_r1cs_cubic(3, 35)[0])
        self.assertFalse(poc.verify_r1cs_cubic(4, 35)[0])

    def test_fiat_shamir_schnorr_completeness_and_soundness(self) -> None:
        y, r, s = poc.schnorr_prove(777777, 123456)
        self.assertTrue(poc.schnorr_verify(y, r, s))
        self.assertFalse(poc.schnorr_verify(y, r, (s + 1) % poc.ZK_Q))

    def test_fri_accepts_low_degree_and_rejects_tampered(self) -> None:
        dom = poc.fri_domain(64)
        evals = poc.eval_poly([3, 1, 4, 1, 5, 9, 2, 6], dom)  # degree < 8
        self.assertTrue(poc.fri_verify(poc.fri_prove(evals, dom, 8), 64, 8))
        tampered = list(evals)
        tampered[5] = (tampered[5] + 7) % poc.FRI_P
        self.assertFalse(poc.fri_verify(poc.fri_prove(tampered, dom, 8), 64, 8))

    def test_fri_accepts_exactly_the_degree_bound(self) -> None:
        rng = random.Random(3)
        dom = poc.fri_domain(64)
        for coeffs in range(1, 17):
            evals = poc.eval_poly([rng.randrange(1, poc.FRI_P) for _ in range(coeffs)], dom)
            for bound in (2, 4, 8, 16):
                self.assertEqual(poc.fri_verify(poc.fri_prove(evals, dom, bound), 64, bound), coeffs <= bound)

    def test_fri_queries_catch_a_forged_final_layer(self) -> None:
        # A random table is far from low degree. The prover claims a constant final layer anyway
        # and answers the queries that belong to that claim.
        rng = random.Random(5)
        dom = poc.fri_domain(64)
        evals = [rng.randrange(poc.FRI_P) for _ in range(64)]
        with mock.patch.object(poc, "fri_fold_layer", self._constant_last_fold(poc.fri_fold_layer)):
            forged = poc.fri_prove(evals, dom, 8)
        self.assertEqual(len(set(forged.final_layer)), 1)
        self.assertFalse(poc.fri_verify(forged, 64, 8))

    @staticmethod
    def _constant_last_fold(fold):  # type: ignore[no-untyped-def]
        def wrapped(evals: list[int], domain: list[int], beta: int) -> tuple[list[int], list[int]]:
            out, dom = fold(evals, domain, beta)
            return (out[:1] * len(out), dom) if len(out) == 8 else (out, dom)

        return wrapped

    def test_fri_openings_are_bound_to_the_commitment(self) -> None:
        # The challenge must depend on every value, also on those past the first 16.
        dom = poc.fri_domain(64)
        evals = poc.eval_poly([3, 1, 4, 1, 5, 9, 2, 6], dom)
        changed = list(evals)
        changed[40] = (changed[40] + 1) % poc.FRI_P
        proof = poc.fri_prove(evals, dom, 8)
        self.assertNotEqual(proof.roots[0], poc.fri_prove(changed, dom, 8).roots[0])
        fx, f_neg_x, path = proof.queries[0][1]
        for bad in ((fx ^ 1, f_neg_x, path), (fx, f_neg_x ^ 1, path), (fx, f_neg_x, path[:-1]), (fx, f_neg_x, path[::-1])):
            queries = [list(q) for q in proof.queries]
            queries[0][1] = bad
            self.assertFalse(poc.fri_verify(poc.FRIProof(proof.roots, proof.final_layer, queries), 64, 8))


if __name__ == "__main__":
    unittest.main()
