"""Unit tests for ML-DSA (Dilithium) Fiat-Shamir with Aborts PoC."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_mldsa_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestMLDSA(unittest.TestCase):
    def test_sign_verify_and_forgery_rejection(self) -> None:
        params = poc.MLDSAParams(eta=2, tau=6, gamma1=1024, gamma2=95232)
        kp = poc.keygen(params, seed=19)
        rng = random.Random(21)
        z, c, attempts = poc.sign(kp, params, b"fips-204-test", rng, enable_abort=True)
        self.assertGreaterEqual(attempts, 1)
        self.assertTrue(poc.verify(kp, params, b"fips-204-test", z, c))
        self.assertFalse(poc.verify(kp, params, b"tampered-msg", z, c))

    def test_abort_reduces_secret_leakage(self) -> None:
        res = poc.run_benchmarks()
        self.assertGreater(res["leakage_cosine_without_abort"], res["leakage_cosine_with_abort"] * 1.5)


if __name__ == "__main__":
    unittest.main()
