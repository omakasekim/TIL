"""Unit tests for IC3 / PDR Property-Directed Reachability PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_ic3_pdr_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestIC3PDR(unittest.TestCase):
    def test_proves_token_ring_mutex_safe_unboundedly(self) -> None:
        ts = poc.make_safe_mutex_ring(4)
        res = poc.ic3_pdr(ts)
        self.assertTrue(res.safe)
        self.assertIsNone(res.cex_depth)
        self.assertGreater(res.learned_clauses, 0)

    def test_detects_counterexample_in_buggy_system(self) -> None:
        ts = poc.make_buggy_counter(4)
        res = poc.ic3_pdr(ts)
        self.assertFalse(res.safe)
        self.assertEqual(res.cex_depth, 1)


if __name__ == "__main__":
    unittest.main()
