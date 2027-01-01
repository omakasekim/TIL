"""Unit tests for Graduate Module 04: Systems Security & Applied Cryptography."""

from __future__ import annotations

import hashlib
import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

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

    def test_merkle_roots_match_rfc_6962(self) -> None:
        # Leaves and roots of the Certificate Transparency reference tree.
        leaves = [
            bytes.fromhex(h)
            for h in ("", "00", "10", "2021", "3031", "40414243", "5051525354555657", "606162636465666768696a6b6c6d6e6f")
        ]
        roots = {
            1: "6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d",
            3: "aeb6bcfe274b70a14fb067a5e5578264db0fa9b51af5e0ba159158f329e06e77",
            5: "4e3bbb1f7b478dcfe71fb631631519a3bca12c9aefca1612bfce4c13a86264d4",
            7: "ddb89be403809e325750d3d263cd78929c2942b7942a34b77e122c9594a74c8c",
            8: "5dc9da79a70659a9ad559cb701ded9a2ab9d823aad2f4960cfe370eff4604328",
        }
        for n, root in roots.items():
            self.assertEqual(poc.MerkleTree(leaves[:n]).root.hex(), root, n)

        def mth(part: list[bytes]) -> bytes:
            if len(part) == 1:
                return hashlib.sha256(b"\x00" + part[0]).digest()
            split = 1 << ((len(part) - 1).bit_length() - 1)
            return hashlib.sha256(b"\x01" + mth(part[:split]) + mth(part[split:])).digest()

        for n in range(1, 40):
            items = [f"tx-{i}".encode() for i in range(n)]
            tree = poc.MerkleTree(items)
            self.assertEqual(tree.root, mth(items))
            for i in range(n):
                self.assertTrue(poc.MerkleTree.verify(items[i], tree.proof(i), tree.root))

    def test_merkle_repeated_last_leaf_changes_the_root(self) -> None:
        short = poc.MerkleTree([b"a", b"b", b"c"])
        self.assertNotEqual(short.root, poc.MerkleTree([b"a", b"b", b"c", b"c"]).root)
        for bad in (-1, 3):
            with self.assertRaises(IndexError):
                short.proof(bad)

    def test_shamir_single_share_excludes_no_secret(self) -> None:
        # Over GF(5) with k = 2, one share must be able to take every value for every secret.
        with mock.patch.object(poc, "PRIME", 5):
            for secret in range(5):
                seen = {poc.shamir_split(secret, k=2, n=2, seed=s)[0][1] for s in range(200)}
                self.assertEqual(seen, set(range(5)))

    def test_shamir_shares_are_fresh_without_a_seed(self) -> None:
        self.assertNotEqual(poc.shamir_split(7, k=3, n=5), poc.shamir_split(7, k=3, n=5))

    def test_shamir_threshold_exact_recovery(self) -> None:
        secret = 987654321012345
        shares = poc.shamir_split(secret, k=3, n=5, seed=99)
        self.assertEqual(poc.shamir_reconstruct([shares[0], shares[2], shares[4]]), secret)
        self.assertNotEqual(poc.shamir_reconstruct([shares[0], shares[1]]), secret)

    def test_timing_experiment_detects_insecure_leak(self) -> None:
        # Other programs add noise to the clock, which can hide the leak in one run but not cause it.
        runs = []
        for _ in range(8):
            runs.append(poc.run_timing_leak_experiment(samples=200, length=256))
            if runs[-1]["insecure_welch_t"] > max(4.5, runs[-1]["constant_time_welch_t"]):
                return
        self.fail(f"no leak seen in {len(runs)} runs: {runs}")


if __name__ == "__main__":
    unittest.main()
