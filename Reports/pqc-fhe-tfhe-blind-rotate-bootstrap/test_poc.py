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

        for b1 in (0, 1):
            for b2 in (0, 1):
                c1 = poc.lwe_encrypt(s_lwe, b1, rng, sigma=1.0)
                c2 = poc.lwe_encrypt(s_lwe, b2, rng, sigma=1.0)
                nand_raw = poc.homomorphic_nand_raw(c1, c2)
                out_bit, err = poc.blind_rotate_and_extract(nand_raw, bk, s_rlwe, rng)
                self.assertEqual(out_bit, 1 - (b1 & b2))
                self.assertLess(err, 2.0)

    def test_benchmark_bootstrapped_maintains_100pct(self) -> None:
        res = poc.run_benchmarks()
        self.assertEqual(res["single_bootstrap_acc"], "16/16")
        self.assertEqual(res["depth_rows"][-1]["boot_acc_pct"], 100.0)
        self.assertLess(res["depth_rows"][-1]["noboot_acc_pct"], 100.0)


if __name__ == "__main__":
    unittest.main()
