"""Unit tests for LU, Gram-Schmidt QR, and Jacobi SVD."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("linalg_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestLinearAlgebra(unittest.TestCase):
    def test_lu_partial_pivoting_exact_solve(self) -> None:
        a = [[0.0, 2.0, 1.0], [1.0, -2.0, -3.0], [-1.0, 1.0, 2.0]]
        b = [-8.0, 0.0, 3.0]
        x = poc.lu_solve(a, b)
        for got, exp in zip(x, [-4.0, -5.0, 2.0]):
            self.assertAlmostEqual(got, exp, places=9)

    def test_mgs_beats_cgs_on_hilbert_matrix(self) -> None:
        h = [[1.0 / (i + j + 1) for j in range(8)] for i in range(8)]
        q_cgs, r_cgs = poc.qr_gram_schmidt(h, modified=False)
        q_mgs, r_mgs = poc.qr_gram_schmidt(h, modified=True)
        self.assertLess(poc.orthogonality_error(q_mgs), poc.orthogonality_error(q_cgs))
        self.assertLess(poc.frob_norm(poc.mat_sub(poc.matmul(q_mgs, r_mgs), h)), 1e-12)

    def test_jacobi_svd_exact_reconstruction(self) -> None:
        a = [[3.0, 1.0, 1.0], [-1.0, 3.0, 1.0], [0.0, 2.0, 4.0], [1.0, 0.0, -2.0]]
        u, s, v = poc.jacobi_svd(a, sweeps=15)
        rec = poc.low_rank_approx(u, s, v, 3)
        self.assertLess(poc.frob_norm(poc.mat_sub(a, rec)), 1e-10)
        self.assertEqual(s, sorted(s, reverse=True))

    def test_singularity_check_does_not_depend_on_scale(self) -> None:
        for scale in (1e-16, 1.0, 1e6):
            singular = [[v * scale for v in row] for row in ([0.1, 0.2, 0.3], [0.4, 0.5, 0.6], [0.7, 0.8, 0.9])]
            with self.assertRaises(ValueError):
                poc.lu_solve(singular, [1.0, 2.0, 4.0])
            x = poc.lu_solve([[2.0 * scale, 0.0], [0.0, 4.0 * scale]], [2.0 * scale, 2.0 * scale])
            self.assertAlmostEqual(x[0], 1.0)
            self.assertAlmostEqual(x[1], 0.5)


if __name__ == "__main__":
    unittest.main()
