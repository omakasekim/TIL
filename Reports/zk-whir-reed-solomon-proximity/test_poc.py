"""Unit tests for WHIR Reed-Solomon Proximity IOP."""

from __future__ import annotations

import copy
import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("zk_whir_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestWhirProximity(unittest.TestCase):
    def test_valid_rs_codeword_verifies(self) -> None:
        rng = random.Random(123)
        for degree, domain_size, fold in ((4, 8, 1), (16, 64, 2), (32, 64, 2), (64, 128, 3), (128, 512, 2)):
            dom = poc.make_domain(domain_size, coset_shift=7)
            coeffs = [rng.randrange(poc.P) for _ in range(degree)]
            proof = poc.whir_prove(coeffs, dom, security_bits=12, fold_vars=fold)
            self.assertTrue(poc.whir_verify(proof, dom, degree, 12, fold), (degree, domain_size, fold))

    def test_corrupted_codeword_rejected(self) -> None:
        rng = random.Random(456)
        dom = poc.make_domain(128, coset_shift=7)
        coeffs = [rng.randrange(poc.P) for _ in range(16)]
        codeword = poc.rs_encode(coeffs, dom)
        quarter = [(v + 5) % poc.P if i % 4 == 0 else v for i, v in enumerate(codeword)]
        too_high = poc.rs_encode(coeffs + [1], dom)  # degree 16 instead of at most 15
        unrelated = [rng.randrange(poc.P) for _ in range(128)]
        for table in (quarter, too_high, unrelated):
            proof = poc.whir_prove(coeffs, dom, 16, first_oracle=table)
            self.assertFalse(poc.whir_verify(proof, dom, 16, 16))

    def test_every_part_of_the_proof_is_checked(self) -> None:
        rng = random.Random(7)
        dom = poc.make_domain(128, coset_shift=5)
        honest = poc.whir_prove([rng.randrange(poc.P) for _ in range(32)], dom, 12)
        self.assertEqual(len(honest.rounds), 2)

        def change_root(p: poc.WhirProof) -> None:
            p.rounds[1].root = bytes(32)

        def change_sumcheck(p: poc.WhirProof) -> None:
            # Keeps the sum of the first two values, so only a later check can notice
            h0, h1, h2 = p.rounds[1].sumcheck[1]
            p.rounds[1].sumcheck[1] = ((h0 + 1) % poc.P, (h1 - 1) % poc.P, h2)

        def change_ood(p: poc.WhirProof) -> None:
            assert p.rounds[0].ood_eval is not None
            p.rounds[0].ood_eval = (p.rounds[0].ood_eval + 1) % poc.P

        def change_opening(p: poc.WhirProof) -> None:
            p.rounds[0].openings[0][0][1] ^= 1

        def drop_opening(p: poc.WhirProof) -> None:
            p.rounds[0].openings.pop()

        def change_final(p: poc.WhirProof) -> None:
            p.final_coeffs[0] = (p.final_coeffs[0] + 1) % poc.P

        def drop_rounds(p: poc.WhirProof) -> None:
            p.rounds = p.rounds[1:]

        for change in (change_root, change_sumcheck, change_ood, change_opening, drop_opening, change_final, drop_rounds):
            bad = copy.deepcopy(honest)
            change(bad)
            self.assertFalse(poc.whir_verify(bad, dom, 32, 12), change.__name__)

    def test_query_model_uses_one_bound_for_both_protocols(self) -> None:
        # 100 bits at rate 1/2 need 100 / (1/2) = 200 queries, and the first round is the same
        self.assertEqual([poc.query_count(100, r) for r in (1, 2, 3, 4)], [200, 100, 67, 50])
        for log_inv_rate in (1, 2, 3):
            whir = poc.query_schedule(100, 20, log_inv_rate, whir=True)
            fri = poc.query_schedule(100, 20, log_inv_rate, whir=False)
            self.assertEqual(whir[0], fri[0])
            self.assertEqual(len(whir), len(fri))
            self.assertLess(poc.model_opening_bytes(whir), poc.model_opening_bytes(fri))

    def test_merkle_tree_authentication_rejects_tamper(self) -> None:
        leaves = [[10], [20], [30], [40], [50], [60], [70], [80]]
        mt = poc.MerkleTree(leaves)
        path = mt.open(3)
        self.assertTrue(poc.MerkleTree.verify(mt.root, 3, [40], path))
        self.assertFalse(poc.MerkleTree.verify(mt.root, 3, [41], path))
        self.assertFalse(poc.MerkleTree.verify(mt.root, 2, [40], path))


if __name__ == "__main__":
    unittest.main()
