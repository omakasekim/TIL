"""Unit tests for Master's Year 2: CHERI Capabilities & Fat Pointers."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("cheri_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestCHERICapabilities(unittest.TestCase):
    def test_valid_in_bounds_access_succeeds(self) -> None:
        hw = poc.CHERIMemory(256)
        cap = hw.root_cap.derive(32, 16, poc.PERM_READ | poc.PERM_WRITE)
        hw.store(cap, b"cheri-safe-bytes")
        self.assertEqual(hw.load(cap, 16), b"cheri-safe-bytes")

    def test_all_five_exploit_classes_trapped_by_cheri(self) -> None:
        res = poc.run_exploit_suite()
        self.assertEqual(len(res), 5)
        for name, outcome in res.items():
            self.assertEqual(outcome["cheri_blocked"], 1, f"CHERI failed to block {name}")
            self.assertEqual(outcome["unsafe_raw_blocked"], 0)

    def test_raw_pointer_exploits_really_take_effect(self) -> None:
        self.assertEqual(set(poc.run_raw_exploits()), set(poc.run_exploit_suite()))
        self.assertTrue(all(poc.run_raw_exploits().values()))

    def test_negative_width_cannot_read_past_the_bounds(self) -> None:
        hw = poc.CHERIMemory(1024)
        cap = hw.root_cap.derive(64, 32, poc.PERM_READ)
        with self.assertRaises(poc.CHERITrap):
            hw.load(cap, -100)

    def test_memory_overhead_counts_tags_of_the_enlarged_heap(self) -> None:
        # Count bits for a heap of 10,000 words of 64 bits, a share of them pointers.
        for density, row in zip((0.1, 0.8), poc.compute_memory_overhead([0.1, 0.8])):
            words = 10_000
            pointers = int(words * density)
            bits = (words - pointers) * 64 + pointers * 128
            bits += bits // 128
            self.assertEqual(row["memory_overhead_pct"], round((bits / (words * 64) - 1) * 100, 2))


if __name__ == "__main__":
    unittest.main()
