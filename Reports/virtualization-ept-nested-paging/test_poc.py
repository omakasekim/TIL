"""Unit tests for Master's Year 2: EPT 2D Nested Paging, PWC & Huge Pages."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("ept_nested_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestEPTNestedPaging(unittest.TestCase):
    def test_naive_4x4_walk_incurs_24_memory_accesses(self) -> None:
        sim = poc.NestedMMUSimulator(tlb_entries=0, use_pwc=False, huge_pages=False)
        _, accesses = sim.translate(0x12345000)
        # (4 + 1) * (4 + 1) - 1 = 24 accesses
        self.assertEqual(accesses, 24)

    def test_huge_pages_reduce_3x3_walk_to_15_accesses(self) -> None:
        sim = poc.NestedMMUSimulator(tlb_entries=0, use_pwc=False, huge_pages=True)
        _, accesses = sim.translate(0x12345000)
        # (3 + 1) * (3 + 1) - 1 = 15 accesses
        self.assertEqual(accesses, 15)

    def test_pwc_and_huge_pages_strictly_beat_naive_under_large_working_set(self) -> None:
        trace = poc.generate_trace(num_pages=2048, num_accesses=1500, seed=7)
        naive = poc.NestedMMUSimulator(tlb_entries=64, use_pwc=False, huge_pages=False)
        pwc = poc.NestedMMUSimulator(tlb_entries=64, use_pwc=True, pwc_entries=32, huge_pages=False)
        huge = poc.NestedMMUSimulator(tlb_entries=64, use_pwc=True, pwc_entries=32, huge_pages=True)
        for addr in trace:
            naive.translate(addr)
            pwc.translate(addr)
            huge.translate(addr)
        self.assertLess(pwc.stats.avg_accesses_per_lookup, naive.stats.avg_accesses_per_lookup)
        self.assertLess(huge.stats.avg_accesses_per_lookup, pwc.stats.avg_accesses_per_lookup)


if __name__ == "__main__":
    unittest.main()
