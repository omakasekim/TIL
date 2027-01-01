"""Unit tests for Max-Flow (Edmonds-Karp & Dinic) and Min-Cut Duality."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("maxflow_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestMaxFlowMinCut(unittest.TestCase):
    def test_clrs_standard_network_and_mincut(self) -> None:
        # Classic 6-node network with known max flow = 23
        net = poc.FlowNetwork(6)
        net.add_edge(0, 1, 16)
        net.add_edge(0, 2, 13)
        net.add_edge(1, 2, 10)
        net.add_edge(1, 3, 12)
        net.add_edge(2, 1, 4)
        net.add_edge(2, 4, 14)
        net.add_edge(3, 2, 9)
        net.add_edge(3, 5, 20)
        net.add_edge(4, 3, 7)
        net.add_edge(4, 5, 4)
        f_ek, _, _ = net.edmonds_karp(0, 5)
        f_dn, _, res = net.dinic(0, 5)
        _, cut_cap = net.extract_min_cut(0, res)
        self.assertEqual(f_ek, 23)
        self.assertEqual(f_dn, 23)
        self.assertEqual(cut_cap, 23)

    def test_dinic_uses_fewer_bfs_than_edmonds_karp(self) -> None:
        net, s, t = poc.build_layered_network(6, 8, seed=11)
        f1, b1, _ = net.edmonds_karp(s, t)
        f2, b2, res = net.dinic(s, t)
        _, cut = net.extract_min_cut(s, res)
        self.assertEqual(f1, f2)
        self.assertEqual(f2, cut)
        self.assertLess(b2, b1)

    def test_dinic_handles_long_paths(self) -> None:
        n = 3000
        net = poc.FlowNetwork(n)
        for i in range(n - 1):
            net.add_edge(i, i + 1, 5 + i % 3)
        self.assertEqual(net.dinic(0, n - 1)[0], 5)

    def test_same_source_and_sink_is_refused(self) -> None:
        net = poc.FlowNetwork(2)
        net.add_edge(0, 1, 1)
        for solver in (net.edmonds_karp, net.dinic):
            with self.assertRaises(ValueError):
                solver(0, 0)

    def test_solvers_match_brute_force_min_cut(self) -> None:
        for seed in range(150):
            rng = random.Random(seed)
            n = rng.randint(2, 6)
            net = poc.FlowNetwork(n)
            for _ in range(rng.randint(0, 14)):
                net.add_edge(rng.randrange(n), rng.randrange(n), rng.randint(0, 9))
            best = min(
                sum(c for u, v, c in net.edges if side >> u & 1 and not side >> v & 1)
                for side in range(1 << n)
                if side & 1 and not side >> (n - 1) & 1
            )
            self.assertEqual(net.edmonds_karp(0, n - 1)[0], best)
            flow, _, residual = net.dinic(0, n - 1)
            self.assertEqual((flow, net.extract_min_cut(0, residual)[1]), (best, best))


if __name__ == "__main__":
    unittest.main()
