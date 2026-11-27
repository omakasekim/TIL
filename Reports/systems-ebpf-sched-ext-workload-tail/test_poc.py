"""Unit tests for Linux sched_ext (eBPF Extensible Scheduler) Tail Latency PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("sys_sched_ext_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestSchedExtTailLatency(unittest.TestCase):
    def test_all_tasks_complete_under_every_policy(self) -> None:
        tasks = poc.generate_mixed_workload(num_cpus=4, utilization=0.80, num_tasks=400, seed=42)
        for pol in ("scx_simple", "eevdf", "scx_lavd"):
            res = poc.simulate_scheduler(tasks, num_cpus=4, policy=pol)
            self.assertEqual(res.completed, 400)
            self.assertLessEqual(res.lc_p50_us, res.lc_p95_us)
            self.assertLessEqual(res.lc_p95_us, res.lc_p99_us)

    def test_scx_lavd_slashes_p99_tail_vs_fifo_under_high_load(self) -> None:
        tasks = poc.generate_mixed_workload(num_cpus=4, utilization=0.90, num_tasks=800, seed=99)
        fifo = poc.simulate_scheduler(tasks, num_cpus=4, policy="scx_simple")
        lavd = poc.simulate_scheduler(tasks, num_cpus=4, policy="scx_lavd")
        self.assertLess(lavd.lc_p99_us, fifo.lc_p99_us * 0.5)


if __name__ == "__main__":
    unittest.main()
