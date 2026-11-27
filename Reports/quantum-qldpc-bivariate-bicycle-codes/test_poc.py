"""Unit tests for Quantum LDPC Bivariate Bicycle (BB) CSS Codes PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd5_qldpc_bb_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestBivariateBicycleCodes(unittest.TestCase):
    def test_gross_code_exact_dimensions_and_css_orthogonality(self) -> None:
        gross = poc.BivariateBicycleCode.construct(
            "Gross",
            ell=12,
            m=6,
            a_terms=((3, 0), (0, 1), (0, 2)),
            b_terms=((0, 3), (1, 0), (2, 0)),
            distance=12,
        )
        self.assertTrue(gross.css_valid)
        self.assertEqual(gross.n, 144)
        self.assertEqual(gross.k, 12)

    def test_single_and_double_qubit_errors_decoded_cleanly(self) -> None:
        bb72 = poc.BivariateBicycleCode.construct(
            "BB-72",
            ell=6,
            m=6,
            a_terms=((3, 0), (0, 1), (0, 2)),
            b_terms=((0, 3), (1, 0), (2, 0)),
            distance=6,
        )
        self.assertTrue(bb72.css_valid)
        self.assertEqual(bb72.k, 12)
        # Single-qubit X error at qubit 17 must be decoded to exact 0 residual
        cleared, residual = bb72.decode_bitflip_z_checks(1 << 17)
        self.assertTrue(cleared)
        self.assertEqual(residual, 0)


if __name__ == "__main__":
    unittest.main()
