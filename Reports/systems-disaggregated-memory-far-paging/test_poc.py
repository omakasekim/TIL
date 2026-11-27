"""Unit tests for Disaggregated Far-Memory Paging & Majority-Stride Prefetching."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("sys_far_mem_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestDisaggregatedFarMemory(unittest.TestCase):
    def test_boyer_moore_majority_stride_detection(self) -> None:
        self.assertEqual(poc.boyer_moore_majority_stride([3, 3, 1, 3, 3, 2, 3]), 3)
        self.assertIsNone(poc.boyer_moore_majority_stride([1, 2, 3, 4, 5, 6]))

    def test_leap_prefetch_slashed_strided_faults_vs_demand_lru(self) -> None:
        m_lru = poc.evaluate_policy("strided", "demand_lru", num_pages=256, local_ratio=0.25, total_ops=1200)
        m_leap = poc.evaluate_policy("strided", "leap_prefetch", num_pages=256, local_ratio=0.25, total_ops=1200)
        self.assertLess(m_leap.page_faults, m_lru.page_faults * 0.4)
        self.assertLess(m_leap.avg_latency_ns, m_lru.avg_latency_ns)

    def test_adaptive_clean_reduces_dirty_evictions(self) -> None:
        m_lru = poc.evaluate_policy("hybrid", "demand_lru", num_pages=256, local_ratio=0.25, total_ops=1600)
        m_adp = poc.evaluate_policy("hybrid", "adaptive_clean", num_pages=256, local_ratio=0.25, total_ops=1600)
        self.assertLessEqual(m_adp.dirty_evictions, m_lru.dirty_evictions)
        self.assertLess(m_adp.avg_latency_ns, m_lru.avg_latency_ns)


if __name__ == "__main__":
    unittest.main()
