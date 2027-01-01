"""Unit tests for Graduate Module 06: Lock-Free Concurrency, ABA & MESI."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("g06_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestGraduateLockFree(unittest.TestCase):
    def test_tagged_cas_and_ebr_prevent_aba_and_uaf(self) -> None:
        u = poc.run_aba_scenario(use_tagged_cas=False, use_ebr=False)
        t = poc.run_aba_scenario(use_tagged_cas=True, use_ebr=True)
        self.assertTrue(u["aba_corruption_detected"])
        self.assertFalse(t["aba_corruption_detected"])
        self.assertEqual(t["freed_while_pinned"], 0)
        self.assertEqual(t["freed_after_unpin"], 2)

    def test_tags_and_ebr_protect_against_different_faults(self) -> None:
        tagged = poc.run_aba_scenario(use_tagged_cas=True, use_ebr=False)
        self.assertTrue(tagged["address_reused"])
        self.assertFalse(tagged["t1_stale_cas_succeeded"])
        self.assertEqual(tagged["freed_while_pinned"], 2)  # T1 could still read freed memory
        ebr = poc.run_aba_scenario(use_tagged_cas=False, use_ebr=True)
        self.assertFalse(ebr["address_reused"])  # an address cannot be recycled under a pinned reader
        self.assertFalse(ebr["t1_stale_cas_succeeded"])
        self.assertEqual(ebr["freed_while_pinned"], 0)

    def test_64b_padding_eliminates_mesi_invalidations(self) -> None:
        u = poc.simulate_mesi_false_sharing(8, 200, padded=False)
        p = poc.simulate_mesi_false_sharing(8, 200, padded=True)
        self.assertGreater(u["rfo_invalidations"], 1000)
        self.assertEqual(p["rfo_invalidations"], 0.0)


if __name__ == "__main__":
    unittest.main()
