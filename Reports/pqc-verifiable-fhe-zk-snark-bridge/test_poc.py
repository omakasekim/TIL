"""Unit tests for Verifiable FHE (vFHE) ZK-SNARK Bridge PoC."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd5_vfhe_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestVerifiableFHEBridge(unittest.TestCase):
    def test_valid_rlwe_encryption_verifies(self) -> None:
        rng = random.Random(101)
        d = 32
        a = [rng.randrange(poc.MOD_Q) for _ in range(d)]
        s = [rng.choice((-1, 0, 1)) for _ in range(d)]
        e = [rng.randint(-4, 4) for _ in range(d)]
        m = [rng.randrange(poc.PLAIN_T) for _ in range(d)]
        c1, proof = poc.prove_vfhe_encryption(a, s, e, m, err_bound=4)
        self.assertTrue(poc.verify_vfhe_proof(proof, a, c1))

    def test_excessive_noise_or_tampered_ciphertext_rejected(self) -> None:
        rng = random.Random(202)
        d = 16
        a = [rng.randrange(poc.MOD_Q) for _ in range(d)]
        s = [rng.choice((-1, 0, 1)) for _ in range(d)]
        e_bad = [12] + [0] * (d - 1)  # exceeds err_bound=4
        m = [1] * d
        c1_bad, proof_bad = poc.prove_vfhe_encryption(a, s, e_bad, m, err_bound=4)
        self.assertFalse(poc.verify_vfhe_proof(proof_bad, a, c1_bad))

        e_ok = [1] * d
        c1, proof = poc.prove_vfhe_encryption(a, s, e_ok, m, err_bound=4)
        c1_tampered = list(c1)
        c1_tampered[2] = (c1_tampered[2] + 5) % poc.MOD_Q
        self.assertFalse(poc.verify_vfhe_proof(proof, a, c1_tampered))


if __name__ == "__main__":
    unittest.main()
