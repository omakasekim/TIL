"""Unit tests for Graduate Module 01: Virtual Memory, MGLRU & THP."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("g01_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestGraduateVM(unittest.TestCase):
    def test_va_4level_decode(self) -> None:
        va = (1 << 39) | (2 << 30) | (3 << 21) | (4 << 12) | 0xABC
        self.assertEqual(poc.split_va_4level(va), (1, 2, 3, 4, 0xABC))

    def test_thp_dominates_4k_tlb_hit_rate(self) -> None:
        r4 = poc.simulate_tlb_reach(64, tlb_entries=64, use_thp_2mb=False)
        r2 = poc.simulate_tlb_reach(64, tlb_entries=64, use_thp_2mb=True)
        self.assertGreater(r2["tlb_hit_rate_pct"], 99.0)
        self.assertLess(r4["tlb_hit_rate_pct"], 5.0)

    def test_mglru_beats_lru_and_fifo_under_scans(self) -> None:
        trace = poc.generate_scan_plus_hot_trace(hot_pages=60, scan_pages=600, length=5000, seed=9)
        self.assertGreater(poc.sim_mglru(trace, 80), poc.sim_lru(trace, 80))
        self.assertGreater(poc.sim_mglru(trace, 80), poc.sim_fifo(trace, 80))


if __name__ == "__main__":
    unittest.main()
