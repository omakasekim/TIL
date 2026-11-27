"""Unit tests for Homomorphic Encryption (BFV Scheme & Noise Budget)."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_bfv_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestBfvHomomorphic(unittest.TestCase):
    def test_homomorphic_add_and_mul_exactness(self) -> None:
        rng = random.Random(123)
        params = poc.BfvParams(n=16, t=17, q=1 << 32, base_bits=8)
        keys = poc.bfv_keygen(params, rng)
        ct_a = poc.bfv_encrypt(keys, 5, rng)
        ct_b = poc.bfv_encrypt(keys, 6, rng)
        ct_sum = poc.bfv_add(params, ct_a, ct_b)
        ct_prod = poc.bfv_mul(keys, ct_a, ct_b)
        self.assertEqual(poc.bfv_decrypt(keys, ct_sum), (5 + 6) % 17)
        self.assertEqual(poc.bfv_decrypt(keys, ct_prod), (5 * 6) % 17)

    def test_noise_budget_decreases_with_multiplication(self) -> None:
        rng = random.Random(456)
        params = poc.BfvParams(n=16, t=17, q=1 << 36, base_bits=8)
        keys = poc.bfv_keygen(params, rng)
        ct1 = poc.bfv_encrypt(keys, 3, rng)
        ct2 = poc.bfv_encrypt(keys, 4, rng)
        b0 = poc.bfv_noise_budget_bits(keys, ct1, 3)
        ct_p = poc.bfv_mul(keys, ct1, ct2)
        b1 = poc.bfv_noise_budget_bits(keys, ct_p, 12)
        self.assertGreater(b0, b1)
        self.assertGreater(b1, 0.0)


if __name__ == "__main__":
    unittest.main()
