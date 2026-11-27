"""Unit tests for PhD-Y2: Post-Quantum Lattice Basis Reduction (LLL & BKZ)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("pqc_lattice_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestLatticeBasisReduction(unittest.TestCase):
    def test_lll_reduces_classic_2d_skewed_basis(self) -> None:
        # Classic skewed basis of Z^2: (1, 0) and (0, 1) scrambled
        basis = [[1, 1], [100, 101]]
        red, _ = poc.lll_reduce(basis, delta=0.99)
        self.assertAlmostEqual(poc.lattice_determinant(red), 1.0, places=5)
        self.assertEqual(poc.norm_sq_i(red[0]), 1)
        self.assertEqual(poc.norm_sq_i(red[1]), 1)

    def test_bkz_preserves_determinant_and_beats_or_matches_lll(self) -> None:
        raw = poc.generate_qary_hard_basis(8, q=1009, seed=7)
        det0 = poc.lattice_determinant(raw)
        lll_b, _ = poc.lll_reduce(raw, delta=0.99)
        bkz_b, nodes, _ = poc.bkz_reduce(raw, block_size=6, delta=0.99)
        self.assertAlmostEqual(poc.lattice_determinant(lll_b) / det0, 1.0, places=4)
        self.assertAlmostEqual(poc.lattice_determinant(bkz_b) / det0, 1.0, places=4)
        self.assertLessEqual(poc.norm_i(bkz_b[0]), poc.norm_i(lll_b[0]) + 1e-6)
        self.assertGreater(nodes, 0)

    def test_lll_lovasz_and_size_reduction_invariants(self) -> None:
        raw = poc.generate_qary_hard_basis(6, q=257, seed=13)
        red, _ = poc.lll_reduce(raw, delta=0.99)
        _, mu, b_sq = poc.gram_schmidt(red)
        for k in range(1, len(red)):
            for j in range(k):
                self.assertLessEqual(abs(mu[k][j]), 0.500001)
            self.assertGreaterEqual(b_sq[k] + 1e-6, (0.99 - mu[k][k - 1] ** 2) * b_sq[k - 1])


if __name__ == "__main__":
    unittest.main()
