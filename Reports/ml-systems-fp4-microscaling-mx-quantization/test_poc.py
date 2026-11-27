"""Unit tests for OCP Microscaling (MXFP4 / MXFP6) Quantization PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd5_mx_fp4_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestMicroscalingMXQuantization(unittest.TestCase):
    def test_mxfp4_and_mxfp6_outperform_int4_pertensor_under_outliers(self) -> None:
        vec = poc.generate_heavy_tail_tensor(1024, outlier_mult=12.0, seed=5)
        s_pt = poc.sqnr_db(vec, poc.quantize_dequantize_int4_pertensor(vec))
        s_mx4 = poc.sqnr_db(vec, poc.quantize_dequantize_mx(vec, poc.FP4_E2M1_LEVELS))
        s_mx6 = poc.sqnr_db(vec, poc.quantize_dequantize_mx(vec, poc.FP6_E2M3_LEVELS))

        self.assertGreater(s_mx4, s_pt + 5.0)
        self.assertGreater(s_mx6, s_mx4 + 8.0)

    def test_mxfp6_gemm_error_low_with_outliers(self) -> None:
        err_mx6 = poc.gemm_rel_error(12, 96, 12, "MXFP6", outlier_mult=10.0, seed=3)
        err_pt = poc.gemm_rel_error(12, 96, 12, "INT4-PerTensor", outlier_mult=10.0, seed=3)
        self.assertLess(err_mx6, 5.0)
        self.assertLess(err_mx6, err_pt)


if __name__ == "__main__":
    unittest.main()
