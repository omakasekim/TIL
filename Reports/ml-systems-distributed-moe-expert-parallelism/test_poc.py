"""Unit tests for Distributed MoE Expert Parallelism PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd5_moe_ep_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestDistributedMoE(unittest.TestCase):
    def test_aux_loss_reduces_straggler_imbalance_and_latency(self) -> None:
        unbal = poc.simulate_moe_step(2048, 8, skew_alpha=1.5, use_aux_balance=False, capacity_factor=3.0, seed=5)
        bal = poc.simulate_moe_step(2048, 8, skew_alpha=1.5, use_aux_balance=True, capacity_factor=3.0, seed=5)
        self.assertLess(bal.imbalance_ratio, unbal.imbalance_ratio)
        self.assertLess(bal.total_step_ms, unbal.total_step_ms)
        self.assertLess(bal.aux_loss, unbal.aux_loss)

    def test_aux_loss_slashes_token_drops_at_cf_125(self) -> None:
        unbal = poc.simulate_moe_step(2048, 8, skew_alpha=1.2, use_aux_balance=False, capacity_factor=1.25, seed=9)
        bal = poc.simulate_moe_step(2048, 8, skew_alpha=1.2, use_aux_balance=True, capacity_factor=1.25, seed=9)
        self.assertGreater(unbal.dropped_pct, 40.0)
        self.assertLess(bal.dropped_pct, 10.0)
        self.assertLess(bal.dropped_pct * 4.0, unbal.dropped_pct)

    def test_imbalance_is_measured_before_the_capacity_limit(self) -> None:
        rows = [poc.simulate_moe_step(1024, 8, 1.5, use_aux_balance=False, capacity_factor=cf, seed=3) for cf in (1.0, 3.0, 4.0)]
        # At CF = 4 every expert can hold all tokens, so nothing is cut off there
        self.assertEqual(rows[2].dropped_pct, 0.0)
        self.assertGreater(rows[2].imbalance_ratio, 3.0)
        self.assertEqual(len({(row.imbalance_ratio, row.aux_loss) for row in rows}), 1)
        self.assertLess(rows[0].expert_gemm_ms, rows[2].expert_gemm_ms)


if __name__ == "__main__":
    unittest.main()
