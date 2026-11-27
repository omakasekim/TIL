"""Unit tests for FALCON / GPV Lattice Trapdoor & Discrete Gaussian Sampling PoC."""

from __future__ import annotations

import importlib.util
import math
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_falcon_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestFalconTrapdoor(unittest.TestCase):
    def test_ntru_trapdoor_sign_and_verify(self) -> None:
        kp = poc.build_ntru_trapdoor(seed=42)
        sigma = 1.5 * math.sqrt(max(kp.gs_sq_norms))
        rng = random.Random(123)
        s1, s2 = poc.falcon_sign(kp, b"falcon-gpv", sigma, rng, use_gaussian=True)
        self.assertTrue(poc.falcon_verify(kp, b"falcon-gpv", s1, s2, norm_bound=sigma * 6.0))
        self.assertFalse(poc.falcon_verify(kp, b"wrong-msg", s1, s2, norm_bound=sigma * 6.0))

    def test_gpv_gaussian_is_far_more_isotropic_than_babai(self) -> None:
        res = poc.run_benchmarks()
        gpv_aniso = res["sigma_rows"][1]["anisotropy_ratio"]
        self.assertLess(gpv_aniso, 3.0)
        self.assertGreater(res["babai_anisotropy_ratio"], gpv_aniso * 5.0)


if __name__ == "__main__":
    unittest.main()
