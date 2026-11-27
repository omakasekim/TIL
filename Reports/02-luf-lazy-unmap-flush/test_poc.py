"""Unit tests for LUF (Lazy Unmap Flush) PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("r02_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestLufPoC(unittest.TestCase):
    def test_luf_reduces_ipi_dramatically_with_zero_sanity_violations(self) -> None:
        v = poc.LufSimulator("vanilla", num_cpus=16, num_pages=256, ro_ratio=0.99, seed=11).run_workload(2000)
        luf = poc.LufSimulator("luf_approach2", num_cpus=16, num_pages=256, ro_ratio=0.99, seed=11).run_workload(2000)
        self.assertLess(luf["ipi_count"], v["ipi_count"] * 0.5)
        self.assertEqual(luf["sanity_violations"], 0.0)
        self.assertEqual(luf["allocator_starvations"], 0.0)

    def test_approach2_enforces_allocator_prerequisites(self) -> None:
        with self.assertRaises(ValueError):
            poc.LufSimulator("luf_approach2", want_init_on_free=True)
        with self.assertRaises(ValueError):
            poc.LufSimulator("luf_approach2", skip_kasan_poison=False)

    def test_write_fault_triggers_flush_before_write(self) -> None:
        sim = poc.LufSimulator("luf_approach2", num_cpus=4, num_pages=8, ro_ratio=1.0, seed=1)
        sim.cpus[0].access(3, 0)
        sim.unmap_and_reclaim(3, is_ro=True)
        self.assertIn(0, sim.pages[3].pending_shootdown_cpus)
        sim.handle_mm_fault_write(3)
        self.assertEqual(len(sim.pages[3].pending_shootdown_cpus), 0)
        self.assertEqual(sim.sanity_violations, 0)


if __name__ == "__main__":
    unittest.main()
