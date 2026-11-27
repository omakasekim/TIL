"""Unit tests for Year 4 Module 13: 2D Convolution & im2col."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y4_13_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestConvolutionIm2Col(unittest.TestCase):
    def test_exact_numerical_equivalence_across_all_three_methods(self) -> None:
        img = poc.make_image(16, 16, seed=9)
        g = poc.make_gaussian_1d(5)
        k2d = poc.outer_kernel(g, g)
        o_dir, m_dir = poc.conv2d_direct(img, k2d)
        o_im2, m_im2 = poc.conv2d_im2col_gemm(img, k2d)
        o_sep, m_sep = poc.conv2d_separable(img, g, g)

        self.assertLess(poc.max_abs_diff(o_dir, o_im2), 1e-9)
        self.assertLess(poc.max_abs_diff(o_dir, o_sep), 1e-9)
        self.assertEqual(m_dir, m_im2)
        self.assertLess(m_sep, m_dir)


if __name__ == "__main__":
    unittest.main()
