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

    def test_too_few_signers_get_an_error_not_a_signature(self) -> None:
        rng = random.Random(161)
        parts, _ = poc.run_frost_dkg(t=3, n=5, rng=rng)
        for quorum in (parts[:2], parts[:1], [parts[0], parts[1], parts[1]]):
            with self.assertRaises(ValueError):
                poc.frost_sign_and_aggregate(quorum, b"msg", rng)

    def test_verify_rejects_z_outside_its_range(self) -> None:
        rng = random.Random(162)
        parts, group_pk = poc.run_frost_dkg(t=2, n=3, rng=rng)
        sig, _ = poc.frost_sign_and_aggregate(parts[:2], b"msg", rng)
        self.assertTrue(poc.schnorr_verify(group_pk, b"msg", sig))
        for z in (sig.z + poc.Q_ORDER, sig.z - poc.Q_ORDER):
            self.assertFalse(poc.schnorr_verify(group_pk, b"msg", poc.FrostSignature(sig.R, z)))

    def test_proof_of_knowledge_stops_a_rogue_key(self) -> None:
        rng = random.Random(163)
        honest = poc.g_exp(rng.randrange(1, poc.Q_ORDER))
        target = rng.randrange(1, poc.Q_ORDER)
        # The attacker publishes g^target / honest, whose logarithm it does not know
        rogue = poc.g_exp(target) * pow(honest, -1, poc.P_MOD) % poc.P_MOD
        self.assertFalse(poc.verify_secret_proof(2, rogue, poc.prove_secret(2, target, rng)))
        proof = poc.prove_secret(2, target, rng)
        self.assertTrue(poc.verify_secret_proof(2, poc.g_exp(target), proof))
        self.assertFalse(poc.verify_secret_proof(3, poc.g_exp(target), proof))  # not replayable


if __name__ == "__main__":
    unittest.main()
