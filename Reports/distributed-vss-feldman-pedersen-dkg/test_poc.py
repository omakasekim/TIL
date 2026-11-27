"""Unit tests for Feldman VSS & Pedersen Distributed Key Generation (DKG)."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("dist_vss_dkg_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestFeldmanPedersenDKG(unittest.TestCase):
    def test_feldman_vss_detects_tampered_share_and_reconstructs(self) -> None:
        rng = random.Random(123)
        secret = 9876543210123456789 % poc.Q
        deal = poc.feldman_deal(secret, t=3, n=5, rng=rng)
        for j in range(1, 6):
            self.assertTrue(poc.feldman_verify_share(j, deal.shares[j], deal.commitments))
        # Tampered share must fail verification
        self.assertFalse(poc.feldman_verify_share(2, (deal.shares[2] + 1) % poc.Q, deal.commitments))
        # Reconstruct from shares 1, 3, 5
        rec = poc.lagrange_reconstruct_at_zero([(1, deal.shares[1]), (3, deal.shares[3]), (5, deal.shares[5])], poc.Q)
        self.assertEqual(rec, secret)

    def test_pedersen_dkg_disqualifies_byzantine_dealers_and_matches_joint_pk(self) -> None:
        rng = random.Random(456)
        res = poc.run_pedersen_dkg(t=4, n=7, byzantine_dealers={2, 6}, rng=rng)
        self.assertEqual(res["disqualified"], [2, 6])
        self.assertEqual(res["qual_size"], 5)
        self.assertTrue(res["pk_verified"])


if __name__ == "__main__":
    unittest.main()
