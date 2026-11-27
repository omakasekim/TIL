"""Unit tests for Year 4 Module 15: GPU Warp Divergence & Memory Coalescing."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y4_15_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestGPUWarpCoalescing(unittest.TestCase):
    def test_warp_divergence_halves_efficiency_per_split(self) -> None:
        u = poc.simulate_warp_branch(lambda lane: 0)
        b2 = poc.simulate_warp_branch(lambda lane: lane % 2)
        b4 = poc.simulate_warp_branch(lambda lane: lane % 4)
        self.assertEqual(u["lane_efficiency_pct"], 100.0)
        self.assertEqual(b2["lane_efficiency_pct"], 50.0)
        self.assertEqual(b4["lane_efficiency_pct"], 25.0)

    def test_soa_coalesced_vs_strided_transactions(self) -> None:
        soa = poc.simulate_memory_coalescing([i * 4 for i in range(32)])
        aos = poc.simulate_memory_coalescing([i * 16 for i in range(32)])
        s32 = poc.simulate_memory_coalescing([i * 128 for i in range(32)])
        self.assertEqual(soa["transactions"], 1.0)
        self.assertEqual(soa["bus_utilization_pct"], 100.0)
        self.assertEqual(aos["transactions"], 4.0)
        self.assertEqual(s32["transactions"], 32.0)


if __name__ == "__main__":
    unittest.main()
