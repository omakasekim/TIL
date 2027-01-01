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

    def test_frame_is_never_free_twice(self) -> None:
        for mode in ("vanilla", "luf_approach1", "luf_approach2"):
            sim = poc.LufSimulator(mode, seed=42)
            sim.run_workload(3000)
            unmapped = sim.free_pool + sim.deferred_hold
            self.assertEqual(len(unmapped), len(set(unmapped)), mode)
            self.assertEqual(len(unmapped), 256 // 4, mode)

    def test_sanity_check_reads_the_tlbs(self) -> None:
        sim = poc.LufSimulator("luf_approach2", num_cpus=4, num_pages=8, seed=1)
        sim.cpus[2].access(5, 0)
        sim.unmap_and_reclaim(5, is_ro=True)
        sim.pages[5].pending_shootdown_cpus.clear()  # a lost shootdown
        self.assertEqual(sim.allocate_page(), 5)
        self.assertEqual(sim.sanity_violations, 1)

    def test_approach1_frees_a_held_frame_once_its_cpus_flushed(self) -> None:
        sim = poc.LufSimulator("luf_approach1", num_cpus=4, num_pages=8, seed=1)
        sim.cpus[1].access(6, 0)
        sim.unmap_and_reclaim(6, is_ro=True)
        self.assertEqual((sim.free_pool, sim.deferred_hold), ([], [6]))
        sim.incidental_context_switch_flush(1)
        self.assertEqual((sim.free_pool, sim.deferred_hold), ([6], []))
        self.assertEqual(sim.allocate_page(), 6)
        self.assertEqual((sim.allocator_starvations, sim.ipi_count), (0, 0))


if __name__ == "__main__":
    unittest.main()
