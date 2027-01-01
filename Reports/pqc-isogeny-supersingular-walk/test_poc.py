"""Unit tests for PhD-Y2: Supersingular Elliptic Curve Isogeny Graphs."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("pqc_isogeny_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestSupersingularIsogeny(unittest.TestCase):
    def test_graph_size_matches_eichler_deuring_formula(self) -> None:
        # For p = 419 = 11 mod 12: |V| = floor(419/12) + 2 = 34 + 2 = 36
        adj, _ = poc.build_supersingular_2_isogeny_graph(419)
        self.assertEqual(len(adj), 36)
        # Every vertex has out-degree 3 (counting multiplicity of 2-isogenies)
        for nbrs in adj.values():
            self.assertEqual(len(nbrs), 3)

    def test_cgl_hash_walk_deterministic_and_sensitive(self) -> None:
        adj, _ = poc.build_supersingular_2_isogeny_graph(227)
        start = (1728 % 227, 0)
        h1 = poc.cgl_hash_walk(adj, start, [1, 0, 1, 1, 0, 0, 1, 0])
        h2 = poc.cgl_hash_walk(adj, start, [1, 0, 1, 1, 0, 0, 1, 0])
        h3 = poc.cgl_hash_walk(adj, start, [1, 0, 1, 0, 0, 0, 1, 0])
        self.assertEqual(h1, h2)
        self.assertNotEqual(h1, h3)

    def test_ramanujan_mixing_tvd_decays_rapidly(self) -> None:
        adj, _ = poc.build_supersingular_2_isogeny_graph(419)
        start = (1728 % 419, 0)
        tvds = poc.measure_mixing_tvd(adj, start, max_steps=10)
        self.assertGreater(tvds[0], 0.8)
        self.assertLess(tvds[-1], 0.15)

    def test_long_walks_reach_the_weighted_limit_not_uniform(self) -> None:
        for p in (107, 227):
            adj, _ = poc.build_supersingular_2_isogeny_graph(p)
            tvds = poc.measure_mixing_tvd(adj, (1728 % p, 0), max_steps=150)
            self.assertAlmostEqual(tvds[-1], poc.limiting_tvd(list(adj), p), places=4)

    def test_edges_are_roots_of_the_modular_polynomial(self) -> None:
        p = 227
        adj, _ = poc.build_supersingular_2_isogeny_graph(p)

        def const(k: int) -> object:
            return poc.Fp2(k % p, 0, p)

        for vertex, neighbors in adj.items():
            x = poc.Fp2(*vertex, p)
            a, b, c = (poc.Fp2(*j, p) for j in neighbors)
            # Phi_2(x, Y) = Y^3 + y2 Y^2 + y1 Y + y0 must equal (Y - a)(Y - b)(Y - c)
            y2 = -(x * x) + x * const(1488) - const(162000)
            y1 = x * x * const(1488) + x * const(40773375) + const(8748000000)
            y0 = x * x * x - x * x * const(162000) + x * const(8748000000) - const(157464000000000)
            self.assertEqual((-(a + b + c), a * b + b * c + a * c, -(a * b * c)), (y2, y1, y0))


if __name__ == "__main__":
    unittest.main()
