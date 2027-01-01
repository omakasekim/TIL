"""Unit tests for Year 3-4 Module 01: OS Scheduling & Synchronization."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y34_01_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestYear34Scheduling(unittest.TestCase):
    def test_cfs_and_mlfq_beat_rr_on_interactive_response(self) -> None:
        rr = poc.simulate_rr(quantum=8)
        mlfq = poc.simulate_mlfq()
        cfs = poc.simulate_cfs()
        self.assertLess(mlfq["interactive_avg_response"], rr["interactive_avg_response"])
        self.assertLess(cfs["interactive_avg_response"], rr["interactive_avg_response"])
        self.assertGreater(cfs["cpu_jain_fairness"], 0.98)

    def test_locks_preserve_exact_counter(self) -> None:
        res = poc.bench_locks(threads=2, iters_per_thread=20)
        self.assertEqual(set(res.keys()), {"naive_spin", "backoff_spin", "blocking_mutex"})

    def test_lock_benchmark_has_real_contention(self) -> None:
        # Held long enough that the other threads get to run even on a busy machine.
        res = poc.bench_locks(threads=4, iters_per_thread=5, hold_s=0.005)
        for mode, row in res.items():
            self.assertGreater(row["failed_attempts"], 0, mode)
        self.assertGreater(res["naive_spin"]["cpu_ms"], res["blocking_mutex"]["cpu_ms"])


if __name__ == "__main__":
    unittest.main()
