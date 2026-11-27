"""Unit tests for Graduate Module 04: Systems Security & Applied Cryptography."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("g04_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestGraduateSecurity(unittest.TestCase):
    def test_merkle_proof_verifies_and_detects_tampering(self) -> None:
        leaves = [f"tx-{i}".encode() for i in range(37)]
        mt = poc.MerkleTree(leaves)
        pr = mt.proof(13)
        self.assertTrue(poc.MerkleTree.verify(leaves[13], pr, mt.root))
        self.assertFalse(poc.MerkleTree.verify(b"tx-13-tampered", pr, mt.root))

    def test_shamir_threshold_exact_recovery(self) -> None:
        secret = 987654321012345
        shares = poc.shamir_split(secret, k=3, n=5, seed=99)
        self.assertEqual(poc.shamir_reconstruct([shares[0], shares[2], shares[4]]), secret)
        self.assertNotEqual(poc.shamir_reconstruct([shares[0], shares[1]]), secret)

    def test_timing_experiment_detects_insecure_leak(self) -> None:
        res = poc.run_timing_leak_experiment(samples=200, length=256)
        self.assertGreater(res["insecure_welch_t"], 4.5)
        self.assertGreater(res["insecure_welch_t"], res["constant_time_welch_t"])


if __name__ == "__main__":
    unittest.main()
