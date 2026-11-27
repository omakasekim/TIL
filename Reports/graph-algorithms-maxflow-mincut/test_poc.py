"""Unit tests for Max-Flow (Edmonds-Karp & Dinic) and Min-Cut Duality."""

from __future__ import annotations

import importlib.util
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


if __name__ == "__main__":
    unittest.main()
