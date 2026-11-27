"""Unit tests for Year 3-4 Module 03: Computer Networks."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y34_03_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestYear34Networks(unittest.TestCase):
    def test_bbr_avoids_bufferbloat_and_loss(self) -> None:
        reno = poc.simulate_tcp("reno")
        bbr = poc.simulate_tcp("bbr")
        self.assertLess(bbr["avg_queue_delay_ms"], reno["avg_queue_delay_ms"] * 0.25)
        self.assertEqual(bbr["loss_pct"], 0.0)
        self.assertGreater(bbr["utilization_pct"], 90.0)

    def test_ospf_shortest_path(self) -> None:
        topo = {"A": [("B", 5), ("C", 1)], "C": [("B", 2)], "B": []}
        self.assertEqual(poc.ospf_dijkstra(topo, "A")["B"], 3)


if __name__ == "__main__":
    unittest.main()
