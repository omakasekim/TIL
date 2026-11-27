"""Unit tests for Master's Year 2: DPDK Poll Mode Driver vs. Kernel IRQ Stack."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("dpdk_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestDPDKPMD(unittest.TestCase):
    def test_rte_ring_burst_fifo_and_capacity(self) -> None:
        ring = poc.RteRing(capacity=16)
        self.assertEqual(ring.enqueue_burst(list(range(20))), 16)
        self.assertEqual(ring.dequeue_burst(8), list(range(8)))
        self.assertEqual(ring.dequeue_burst(16), list(range(8, 16)))

    def test_dpdk_pmd_achieves_10gbe_line_rate_while_kernel_drops(self) -> None:
        k = poc.simulate_packet_forwarding("kernel_irq", 14.88, burst_size=1)
        d = poc.simulate_packet_forwarding("dpdk_pmd", 14.88, burst_size=32)
        self.assertEqual(d.drop_rate_pct, 0.0)
        self.assertGreater(k.drop_rate_pct, 85.0)
        self.assertGreater(d.delivered_mpps / k.delivered_mpps, 10.0)


if __name__ == "__main__":
    unittest.main()
