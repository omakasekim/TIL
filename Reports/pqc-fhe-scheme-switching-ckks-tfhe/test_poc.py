"""Unit tests for FHE Scheme Switching (CKKS <-> TFHE)."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("pqc_fhe_switch_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestFheSchemeSwitching(unittest.TestCase):
    def test_ckks_linear_homomorphism_accuracy(self) -> None:
        rng = random.Random(11)
        sk = poc.keygen(rng)
        v1 = [0.25, -0.5, 0.75, -0.1]
        v2 = [0.1, 0.2, -0.25, 0.4]
        c1 = poc.ckks_encrypt(v1, sk, rng)
        c2 = poc.ckks_encrypt(v2, sk, rng)
        c_sum = poc.ckks_add(c1, c2)
        dec = poc.ckks_decrypt(c_sum, sk)[:4]
        for got, exp in zip(dec, [a + b for a, b in zip(v1, v2)]):
            self.assertAlmostEqual(got, exp, delta=0.01)

    def test_ckks_to_tfhe_relu_scheme_switching(self) -> None:
        rng = random.Random(22)
        sk = poc.keygen(rng)
        xs = [-0.9, -0.4, 0.0, 0.35, 0.85]
        ct = poc.ckks_encrypt(xs, sk, rng)
        lwes = [poc.sample_extract_and_mod_switch(ct, i, range_max=2.0) for i in range(len(xs))]
        booted = [poc.tfhe_functional_bootstrap_lut(l, sk, lambda v: max(0.0, v), rng, range_max=2.0) for l in lwes]
        ct_out = poc.repack_lwe_to_ckks(booted, sk, rng, range_max=2.0)
        dec = poc.ckks_decrypt(ct_out, sk)[: len(xs)]
        for got, x in zip(dec, xs):
            self.assertAlmostEqual(got, max(0.0, x), delta=0.06)


if __name__ == "__main__":
    unittest.main()
