"""Unit tests for Mixture-of-Experts (MoE) Sparse Routing & Load Balancing PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_moe_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestMoELoadBalancing(unittest.TestCase):
    def test_aux_loss_eliminates_collapse_and_reduces_token_drops(self) -> None:
        res = poc.run_benchmarks()
        self.assertGreater(res["collapsed"]["drop_rate_pct"], 30.0)
        self.assertLess(res["balanced"]["drop_rate_pct"], 5.0)
        self.assertGreater(res["balanced"]["entropy"], res["collapsed"]["entropy"] + 0.25)
        self.assertLess(res["balanced"]["aux_loss"], res["collapsed"]["aux_loss"])


if __name__ == "__main__":
    unittest.main()
