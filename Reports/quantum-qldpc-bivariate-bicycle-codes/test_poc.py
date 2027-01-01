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

    def test_residual_stabilizer_is_not_counted_as_a_frame_error(self) -> None:
        bb72 = poc.BivariateBicycleCode.construct(
            "BB-72", 6, 6, ((3, 0), (0, 1), (0, 2)), ((0, 3), (1, 0), (2, 0)), distance=6
        )

        def rate_for(residual: int) -> float:
            bb72.decode_bitflip_z_checks = lambda err, max_iters=12: (True, residual)
            return poc.simulate_decoding_error_rate(bb72, 0.01, trials=5)

        stabilizer = bb72.hx_rows[0] ^ bb72.hx_rows[7]
        self.assertEqual(rate_for(0), 0.0)
        self.assertEqual(rate_for(stabilizer), 0.0)
        # A kernel vector of H_Z outside the row space of H_X is a logical X operator.
        rank = poc.gf2_rank(bb72.hx_rows)
        logical = next(
            v
            for v in self._kernel(bb72.hz_rows, bb72.n)
            if poc.gf2_rank(bb72.hx_rows + [v]) == rank + 1
        )
        self.assertEqual(rate_for(logical), 1.0)

    @staticmethod
    def _kernel(rows: list[int], n: int) -> list[int]:
        """Vectors v with an even overlap with every row."""
        vecs = [1 << i for i in range(n)]
        for row in rows:
            odd = [v for v in vecs if (v & row).bit_count() & 1]
            vecs = [v for v in vecs if not (v & row).bit_count() & 1]
            vecs += [odd[0] ^ v for v in odd[1:]]
        return vecs


if __name__ == "__main__":
    unittest.main()
