"""Unit tests for FROST Threshold Schnorr Signatures & Pedersen DKG."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("pqc_frost_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestFrostThreshold(unittest.TestCase):
    def test_any_t_subset_produces_valid_single_key_schnorr_sig(self) -> None:
        rng = random.Random(314)
        parts, group_pk = poc.run_frost_dkg(t=3, n=5, rng=rng)
        msg = b"block-header-42"
        for subset in ([0, 1, 2], [0, 2, 4], [2, 3, 4]):
            quorum = [parts[i] for i in subset]
            sig, culprit = poc.frost_sign_and_aggregate(quorum, msg, rng)
            self.assertIsNone(culprit)
            self.assertIsNotNone(sig)
            assert sig is not None
            self.assertTrue(poc.schnorr_verify(group_pk, msg, sig))
            self.assertFalse(poc.schnorr_verify(group_pk, b"tampered", sig))

    def test_corrupt_share_identifies_exact_malicious_signer(self) -> None:
        rng = random.Random(271)
        parts, _ = poc.run_frost_dkg(t=4, n=7, rng=rng)
        quorum = parts[1:5]
        sig, culprit = poc.frost_sign_and_aggregate(quorum, b"msg", rng, corrupt_pid=quorum[2].pid)
        self.assertIsNone(sig)
        self.assertEqual(culprit, quorum[2].pid)


if __name__ == "__main__":
    unittest.main()
