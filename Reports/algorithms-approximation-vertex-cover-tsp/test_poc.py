"""Unit tests for Masters-Y1 Module 19: Approximation Algorithms (VC & Metric TSP)."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("m19_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestApproximationAlgorithms(unittest.TestCase):
    def test_vertex_cover_2approx_never_exceeds_2x_opt(self) -> None:
        rng = random.Random(7)
        edges = [(i, j) for i in range(18) for j in range(i + 1, 18) if rng.random() < 0.25]
        opt = poc.exact_vertex_cover(edges)
        apx = poc.approx_2_vertex_cover(edges)
        grd = poc.greedy_vertex_cover(edges)
        self.assertTrue(poc.is_valid_vc(edges, opt))
        self.assertTrue(poc.is_valid_vc(edges, apx))
        self.assertTrue(poc.is_valid_vc(edges, grd))
        self.assertLessEqual(len(apx), 2 * len(opt))
        self.assertGreaterEqual(len(apx), len(opt))

    def test_christofides_and_mst_satisfy_theoretical_bounds(self) -> None:
        rng = random.Random(13)
        pts = [(rng.uniform(0, 100), rng.uniform(0, 100)) for _ in range(11)]
        d = poc.dist_matrix(pts)
        opt = poc.held_karp_exact_tsp(d)
        mst = poc.tsp_mst_2approx(d)
        chr_len = poc.tsp_christofides_1_5approx(d)
        self.assertGreaterEqual(mst, opt - 1e-6)
        self.assertGreaterEqual(chr_len, opt - 1e-6)
        self.assertLessEqual(mst, 2.0 * opt + 1e-6)
        self.assertLessEqual(chr_len, 1.5 * opt + 1e-6)


if __name__ == "__main__":
    unittest.main()
