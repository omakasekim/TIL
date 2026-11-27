"""Unit tests for Spectre v1 Bounds-Check Bypass & Mitigations PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_spectre_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestSpectreV1(unittest.TestCase):
    def test_unmitigated_leaks_full_secret_and_mitigations_block_it(self) -> None:
        r_none = poc.run_spectre_attack("none", seed=42)
        r_lfence = poc.run_spectre_attack("lfence", seed=42)
        r_mask = poc.run_spectre_attack("index_mask", seed=42)

        self.assertEqual(r_none["leak_rate_pct"], 100.0)
        self.assertEqual(r_none["recovered_ascii"], "SECRET_KEY_2026!")
        self.assertEqual(r_lfence["leak_rate_pct"], 0.0)
        self.assertEqual(r_mask["leak_rate_pct"], 0.0)
        self.assertLess(r_mask["avg_benign_cycles"], r_lfence["avg_benign_cycles"])


if __name__ == "__main__":
    unittest.main()
