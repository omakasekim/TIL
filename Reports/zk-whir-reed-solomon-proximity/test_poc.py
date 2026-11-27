"""Unit tests for WHIR Reed-Solomon Proximity IOP."""

from __future__ import annotations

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
        dom = poc.make_domain(64, coset_shift=7)
        coeffs = [rng.randrange(poc.P) for _ in range(16)]
        cw = poc.rs_encode(coeffs, dom)
        proof = poc.whir_prove(cw, dom, degree_bound=16, num_queries=10, rng=rng)
        self.assertTrue(poc.whir_verify(proof, dom, degree_bound=16))

    def test_corrupted_codeword_rejected(self) -> None:
        rng = random.Random(456)
        dom = poc.make_domain(64, coset_shift=7)
        coeffs = [rng.randrange(poc.P) for _ in range(16)]
        cw = poc.rs_encode(coeffs, dom)
        for i in range(0, 64, 4):
            cw[i] = (cw[i] + 5) % poc.P
        proof = poc.whir_prove(cw, dom, degree_bound=16, num_queries=10, rng=rng)
        self.assertFalse(poc.whir_verify(proof, dom, degree_bound=16))

    def test_merkle_tree_authentication_rejects_tamper(self) -> None:
        leaves = [10, 20, 30, 40, 50, 60, 70, 80]
        mt = poc.MerkleTree(leaves)
        path = mt.open(3)
        self.assertTrue(poc.MerkleTree.verify(mt.root, 3, 40, path))
        self.assertFalse(poc.MerkleTree.verify(mt.root, 3, 41, path))


if __name__ == "__main__":
    unittest.main()
