"""Unit tests for PhD-Y2: CXL.cache / CXL.mem Coherence (MESI + Bias Modes)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("sys_cxl_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestCXLCoherence(unittest.TestCase):
    def test_swmr_and_data_coherence_across_host_device_pingpong(self) -> None:
        cxl = poc.CXLCoherenceSystem(num_lines=8, bias_mode="HOST_BIAS")
        cxl.access("HOST", "WRITE", 0, val=100)
        self.assertEqual(cxl.access("DEVICE", "READ", 0), 100)
        self.assertEqual(cxl.host_cache[0].state, "S")
        self.assertEqual(cxl.dev_cache[0].state, "S")

        cxl.access("DEVICE", "WRITE", 0, val=250)
        self.assertEqual(cxl.host_cache[0].state, "I")
        self.assertEqual(cxl.dev_cache[0].state, "M")
        self.assertEqual(cxl.access("HOST", "READ", 0), 250)

    def test_device_bias_eliminates_host_snoops_on_device_local_workload(self) -> None:
        hb = poc.run_workload(device_share=1.0, bias_mode="HOST_BIAS", num_ops=200)
        db = poc.run_workload(device_share=1.0, bias_mode="DEVICE_BIAS", num_ops=200)
        self.assertEqual(db["cxl_snoops"], 0)
        self.assertGreater(hb["cxl_snoops"], 0)
        self.assertLess(db["avg_latency_ns"], hb["avg_latency_ns"])

    def test_bias_flip_preserves_dirty_data(self) -> None:
        cxl = poc.CXLCoherenceSystem(num_lines=4, bias_mode="HOST_BIAS")
        cxl.access("HOST", "WRITE", 2, val=777)
        cxl.flip_bias("DEVICE_BIAS")
        self.assertEqual(cxl.bias_flips, 1)
        snoops_before = cxl.cxl_snoops
        self.assertEqual(cxl.access("DEVICE", "READ", 2), 777)
        self.assertEqual(cxl.cxl_snoops, snoops_before)


if __name__ == "__main__":
    unittest.main()
