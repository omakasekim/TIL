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
        u = poc.run_aba_scenario(use_tagged_cas=False)
        t = poc.run_aba_scenario(use_tagged_cas=True)
        self.assertTrue(u["aba_corruption_detected"])
        self.assertFalse(t["aba_corruption_detected"])
        self.assertEqual(t["ebr_freed_while_pinned"], 0)
        self.assertEqual(t["ebr_freed_after_unpin"], 1)

    def test_64b_padding_eliminates_mesi_invalidations(self) -> None:
        u = poc.simulate_mesi_false_sharing(8, 200, padded=False)
        p = poc.simulate_mesi_false_sharing(8, 200, padded=True)
        self.assertGreater(u["rfo_invalidations"], 1000)
        self.assertEqual(p["rfo_invalidations"], 0.0)


if __name__ == "__main__":
    unittest.main()
