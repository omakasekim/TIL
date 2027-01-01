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

    def test_eevdf_picks_only_eligible_tasks(self) -> None:
        # Task 1 has the earliest deadline but has already run more than its fair share.
        queue = [(110.0, 0, 1), (120.0, 1, 2), (130.0, 2, 3)]
        vruntime = {1: 100.0, 2: 20.0, 3: 30.0}
        weights = {1: 1.0, 2: 1.0, 3: 1.0}
        last_cpu = {1: 0, 2: 0, 3: 0}
        self.assertEqual(poc.pick_next(queue, "eevdf", 0, last_cpu, vruntime, weights)[2], 2)

    def test_lavd_probes_the_four_earliest_deadlines(self) -> None:
        # A valid heap whose 3rd earliest deadline sits in slot 4, past the first 4 slots.
        queue = [(10.0, 0, 0), (11.0, 1, 1), (50.0, 2, 2), (60.0, 3, 3), (12.0, 4, 4)]
        last_cpu = {0: 1, 1: 1, 2: 1, 3: 1, 4: 0}
        vruntime = dict.fromkeys(range(5), 0.0)
        weights = dict.fromkeys(range(5), 1.0)
        self.assertEqual(poc.pick_next(queue, "scx_lavd", 0, last_cpu, vruntime, weights)[2], 4)

    def test_readme_table_matches_the_simulator(self) -> None:
        readme = (Path(__file__).parent / "README.md").read_text(encoding="utf-8")
        for load in (0.50, 0.70, 0.85, 0.92):
            tasks = poc.generate_mixed_workload(num_cpus=4, utilization=load, num_tasks=1200, seed=2026)
            fifo, eevdf, lavd = (
                poc.simulate_scheduler(tasks, num_cpus=4, policy=pol)
                for pol in ("scx_simple", "eevdf", "scx_lavd")
            )
            row = (
                f"| {load:.0%} Load | {fifo.lc_p99_us:,} | {eevdf.lc_p99_us:,} | **{lavd.lc_p99_us:,}** "
                f"| {lavd.batch_avg_us:,} | {eevdf.migrations:,} vs. **{lavd.migrations:,}** |"
            )
            self.assertIn(row, readme)


if __name__ == "__main__":
    unittest.main()
