"""Unit tests for Post-Quantum Ring-LWE & Negacyclic NTT."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_rlwe_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestRingLweNtt(unittest.TestCase):
    def test_ntt_matches_schoolbook_exactly(self) -> None:
        rng = random.Random(42)
        for n in (16, 32, 64, 128):
            a = [rng.randrange(poc.Q) for _ in range(n)]
            b = [rng.randrange(poc.Q) for _ in range(n)]
            p_sb, ops_sb = poc.poly_mul_schoolbook(a, b)
            p_ntt, ops_ntt = poc.poly_mul_ntt(a, b)
            self.assertEqual(p_sb, p_ntt)
            if n >= 64:
                self.assertLess(ops_ntt, ops_sb)

    def test_rlwe_encrypt_decrypt_roundtrip(self) -> None:
        rng = random.Random(99)
        kp = poc.rlwe_keygen(128, eta=3, rng=rng)
        msg = [rng.randint(0, 1) for _ in range(128)]
        ct = poc.rlwe_encrypt(kp, msg, eta=3, rng=rng)
        self.assertEqual(poc.rlwe_decrypt(kp, ct), msg)

    def test_rlwe_wrong_secret_key_fails(self) -> None:
        rng = random.Random(101)
        kp1 = poc.rlwe_keygen(64, eta=3, rng=rng)
        kp2 = poc.rlwe_keygen(64, eta=3, rng=rng)
        msg = [i % 2 for i in range(64)]
        ct = poc.rlwe_encrypt(kp1, msg, eta=3, rng=rng)
        self.assertNotEqual(poc.rlwe_decrypt(kp2, ct), msg)


if __name__ == "__main__":
    unittest.main()
