"""Unit tests for Kernel-Bypass CXL 3.0 Pooled Memory Allocator PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd5_cxl_pooled_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestCXLPooledAllocator(unittest.TestCase):
    def test_cxl_bypass_beats_kernel_fault_and_static_swap(self) -> None:
        trace = poc.generate_zipf_trace(num_pages=120, num_accesses=3000, hot_fraction=0.25, seed=11)
        r_static = poc.simulate_access_mode("static_partition", 120, 42, trace)
        r_kernel = poc.simulate_access_mode("kernel_fault_migrate", 120, 42, trace)
        r_bypass = poc.simulate_access_mode("cxl_kernel_bypass", 120, 42, trace)

        self.assertLess(r_bypass["avg_ns"], r_kernel["avg_ns"])
        self.assertLess(r_kernel["avg_ns"], r_static["avg_ns"])
        self.assertLess(r_bypass["avg_ns"], 210.0)

    def test_cxl_pool_eliminates_stranded_memory_under_skew(self) -> None:
        res = poc.simulate_cluster_utilization([144, 40, 40, 32], local_per_host_gb=32, pool_gb=128)
        self.assertEqual(res["cxl_fulfilled_pct"], 100.0)
        self.assertEqual(res["cxl_stranded_gb"], 0.0)
        self.assertLess(res["static_fulfilled_pct"], 75.0)
        self.assertGreater(res["static_stranded_gb"], 60.0)


if __name__ == "__main__":
    unittest.main()
