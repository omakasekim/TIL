"""Unit tests for Masters-Y1 Module 06: Kernel RCU & Quiescent-State Reclamation."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("m06_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestKernelRCU(unittest.TestCase):
    def test_reader_pins_old_version_until_unlock(self) -> None:
        rcu = poc.RCUSubsystem(num_cores=2)
        node0 = rcu.rcu_read_lock(0)
        self.assertEqual(node0.version, 0)

        # Writer publishes version 1 while core 0 still reads version 0
        node1 = rcu.rcu_update("gw-1")
        self.assertEqual(node1.version, 1)
        rcu.report_quiescent_state(1)

        # Cannot reclaim version 0 yet because core 0 is still in read-side CS
        self.assertEqual(rcu.try_reclaim(), 0)
        self.assertEqual(rcu.reclaimed_count, 0)

        # Core 0 exits read-side CS -> quiescent state passed -> reclaim succeeds
        rcu.rcu_read_unlock(0)
        self.assertEqual(rcu.try_reclaim(), 1)
        self.assertEqual(rcu.reclaimed_count, 1)

    def test_grace_period_drains_all_retired_nodes(self) -> None:
        res = poc.simulate_grace_period_dynamics(num_cores=8, ticks=300, write_prob=0.25, seed=11)
        self.assertEqual(res["reclaimed"], res["writes"])
        self.assertEqual(res["pending_after_drain"], 0.0)
        self.assertGreater(res["writes"], 20.0)

    def test_rcu_scales_far_better_than_rwlock_and_spinlock(self) -> None:
        r2 = poc.simulate_sync_cost(num_cores=2, read_ratio=0.95, ops=4000, seed=1)
        r16 = poc.simulate_sync_cost(num_cores=16, read_ratio=0.95, ops=4000, seed=1)
        self.assertGreater(r16["rcu_mops"], r16["rwlock_mops"] * 5.0)
        self.assertGreater(r16["rcu_mops"], r2["rcu_mops"] * 3.0)
        self.assertGreater(r16["rwlock_mops"], r16["spinlock_mops"])


if __name__ == "__main__":
    unittest.main()
