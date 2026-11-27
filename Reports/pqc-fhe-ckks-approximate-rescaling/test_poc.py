"""Unit tests for CKKS Approximate Homomorphic Encryption & Rescaling PoC."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_ckks_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestCKKS(unittest.TestCase):
    def test_encode_decode_roundtrip(self) -> None:
        vec = [0.5, -1.25, 0.75, 0.1, -0.9, 0.33, 1.5, -0.42]
        poly = poc.ckks_encode(vec, n=16, scale=1 << 20)
        dec = poc.ckks_decode(poly, scale=float(1 << 20))
        for a, b in zip(vec, dec):
            self.assertAlmostEqual(a, b, places=4)

    def test_rescaled_depth3_preserves_precision_while_unrescaled_overflows(self) -> None:
        res = poc.run_benchmarks()
        d3 = res["depth_rows"][-1]
        self.assertLess(d3["rescaled_max_err"], 1e-3)
        self.assertGreater(d3["unrescaled_max_err"], 0.1)
        self.assertEqual(d3["rescaled_log2_scale"], 20.0)
        self.assertLess(res["poly_x2_plus_x_max_err"], 1e-3)


if __name__ == "__main__":
    unittest.main()
