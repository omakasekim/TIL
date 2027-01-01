"""Unit tests for Year 4 Module 14: Embedded RTOS (RMS vs. EDF)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y4_14_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestRTOS(unittest.TestCase):
    def test_edf_schedules_high_utilization_where_rms_misses(self) -> None:
        # U = 2/5 + 2/7 + 3/10 = 0.9857 > RMS bound
        tasks = [
            poc.PeriodicTask("T1", 5, 2),
            poc.PeriodicTask("T2", 7, 2),
            poc.PeriodicTask("T3", 10, 3),
        ]
        rta_ok, _ = poc.rms_response_time_analysis(tasks)
        self.assertFalse(rta_ok)
        r_rms = poc.simulate_rtos(tasks, "rms", horizon=210)
        r_edf = poc.simulate_rtos(tasks, "edf", horizon=210)
        self.assertGreater(r_rms["deadline_misses"], 0)
        self.assertEqual(r_edf["deadline_misses"], 0)

    def test_liu_layland_bound_matches_formula(self) -> None:
        self.assertAlmostEqual(poc.liu_layland_bound(3), 0.7798, places=3)

    def test_horizon_is_simulated_in_full(self) -> None:
        # Hyperperiod 70: a 210-tick window must hold exactly three repeats of it
        tasks = [
            poc.PeriodicTask("T1", 5, 2),
            poc.PeriodicTask("T2", 7, 2),
            poc.PeriodicTask("T3", 10, 3),
        ]
        one = poc.simulate_rtos(tasks, "edf")
        three = poc.simulate_rtos(tasks, "edf", horizon=210)
        self.assertEqual((one["hyperperiod"], one["simulated_ticks"]), (70, 70))
        self.assertEqual((three["hyperperiod"], three["simulated_ticks"]), (70, 210))
        self.assertEqual(three["completed_jobs"], 3 * one["completed_jobs"])
        self.assertEqual(three["completed_jobs"], 210 // 5 + 210 // 7 + 210 // 10)


if __name__ == "__main__":
    unittest.main()
