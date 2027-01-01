"""Unit tests for KZG Polynomial Commitment Scheme PoC."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_kzg_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestKZG(unittest.TestCase):
    def test_single_opening_and_forged_rejection(self) -> None:
        srs = poc.trusted_setup(max_degree=64, seed=9)
        rng = random.Random(10)
        coeffs = [rng.randrange(1, poc.R) for _ in range(33)]
        c = poc.kzg_commit(srs, coeffs)
        z = 12345
        y, pi = poc.kzg_open(srs, coeffs, z)
        self.assertTrue(poc.kzg_verify(srs, c, z, y, pi))
        self.assertFalse(poc.kzg_verify(srs, c, z, (y + 1) % poc.R, pi))

    def test_batch_multipoint_opening(self) -> None:
        srs = poc.trusted_setup(max_degree=64, seed=12)
        coeffs = [3, 1, 4, 1, 5, 9, 2, 6, 5]
        c = poc.kzg_commit(srs, coeffs)
        zs = [10, 20, 30, 40]
        ys, pi = poc.kzg_batch_open(srs, coeffs, zs)
        self.assertTrue(poc.kzg_batch_verify(srs, c, zs, ys, pi))
        bad_ys = list(ys)
        bad_ys[1] = (bad_ys[1] + 1) % poc.R
        self.assertFalse(poc.kzg_batch_verify(srs, c, zs, bad_ys, pi))

    def test_batch_verify_rejects_repeated_points(self) -> None:
        # f = (X - 7)^2 * (X + 3) is 0 at 7, so the values 1 and 2 below are both false
        srs = poc.trusted_setup(max_degree=8, seed=5)
        square = poc.poly_mul([-7 % poc.R, 1], [-7 % poc.R, 1])
        c = poc.kzg_commit(srs, poc.poly_mul(square, [3, 1]))
        self.assertFalse(poc.kzg_batch_verify(srs, c, [7, 7], [1, 2], poc.kzg_commit(srs, [3, 1])))
        with self.assertRaises(ValueError):
            poc.kzg_batch_open(srs, [1, 2, 3], [7, 7])

    def test_proof_outside_the_subgroup_is_rejected(self) -> None:
        srs = poc.trusted_setup(max_degree=8, seed=5)
        c = poc.kzg_commit(srs, [1, 2, 3])
        y, pi = poc.kzg_open(srs, [1, 2, 3], 4)
        outside = poc.P_GROUP - 1  # order 2
        self.assertFalse(poc.kzg_verify(srs, c, 4, y, outside))
        self.assertFalse(poc.kzg_verify(srs, outside, 4, y, pi))
        self.assertFalse(poc.kzg_batch_verify(srs, c, [4], [y], 0))


if __name__ == "__main__":
    unittest.main()
