"""Unit tests for TFHE Functional Bootstrapping & Blind Rotation PoC."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_tfhe_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestTFHEBootstrap(unittest.TestCase):
    def test_blind_rotation_refreshes_noisy_lwe_and_computes_nand(self) -> None:
        rng = random.Random(55)
        s_lwe = [rng.choice((0, 1)) for _ in range(poc.N_LWE)]
        s_rlwe = [rng.choice((0, 1)) for _ in range(poc.N_RING)]
        bk = [poc.rgsw_encrypt_bit(s_rlwe, si, rng) for si in s_lwe]
        ksk = poc.key_switch_keygen(s_rlwe, s_lwe, rng)

        for b1 in (0, 1):
            for b2 in (0, 1):
                c1 = poc.lwe_encrypt(s_lwe, b1, rng, sigma=1.0)
                c2 = poc.lwe_encrypt(s_lwe, b2, rng, sigma=1.0)
                nand_raw = poc.homomorphic_nand_raw(c1, c2)
                out = poc.bootstrap(nand_raw, bk, ksk)  # public keys only
                expected = 1 - (b1 & b2)
                self.assertEqual(poc.lwe_decrypt(s_lwe, out), expected)
                self.assertLessEqual(abs(poc.lwe_phase_error(s_lwe, out, expected)), 3)

    def test_key_and_modulus_switch_keeps_the_phase(self) -> None:
        rng = random.Random(56)
        s_lwe = [rng.choice((0, 1)) for _ in range(poc.N_LWE)]
        s_big = [rng.choice((0, 1)) for _ in range(poc.N_RING)]
        ksk = poc.key_switch_keygen(s_big, s_lwe, rng)
        for _ in range(50):
            a = [rng.randrange(poc.Q_RLWE) for _ in s_big]
            phase = rng.randrange(-20, 20)
            b = (sum(x * y for x, y in zip(a, s_big)) + phase * poc.Q_RLWE // poc.Q_LWE) % poc.Q_RLWE
            out = poc.key_and_modulus_switch(poc.LWECiphertext(a, b), ksk)
            self.assertLessEqual(abs(poc.center_mod(poc.lwe_phase(s_lwe, out) - phase, poc.Q_LWE)), 4)

    def test_benchmark_bootstrapped_maintains_100pct(self) -> None:
        res = poc.run_benchmarks()
        self.assertEqual(res["single_bootstrap_acc"], "16/16")
        self.assertEqual(res["depth_rows"][-1]["boot_acc_pct"], 100.0)
        self.assertLess(res["depth_rows"][-1]["noboot_acc_pct"], 100.0)


if __name__ == "__main__":
    unittest.main()
