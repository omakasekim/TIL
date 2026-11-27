"""Unit tests for Linux v6.17 Mitigations Resolver & Proxy Execution PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("r01_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestKernel617PoC(unittest.TestCase):
    def test_vector_grouping_excludes_hypervisor_mitigations_on_baremetal(self) -> None:
        baremetal = poc.resolve_mitigations({"user-to-kernel"})
        names = {m.name for m in baremetal}
        self.assertIn("PTI (Meltdown)", names)
        self.assertNotIn("L1TF (L1D Flush)", names)
        self.assertNotIn("SMT Disable (nosmt)", names)

    def test_unknown_vector_rejected(self) -> None:
        with self.assertRaises(ValueError):
            poc.resolve_mitigations({"invalid-vector"})

    def test_proxy_execution_bounds_high_priority_latency(self) -> None:
        std = poc.simulate_scheduler("standard", mid_tasks_count=6, mid_burst=25)
        px = poc.simulate_scheduler("proxy_exec", mid_tasks_count=6, mid_burst=25)
        self.assertGreater(std["high_prio_response_ticks"], 150)
        self.assertLessEqual(px["high_prio_response_ticks"], 25)
        self.assertGreater(px["proxy_donated_ticks"], 0)

    def test_proxy_execution_matches_pi_response_bound(self) -> None:
        pi = poc.simulate_scheduler("pi", mid_tasks_count=4, mid_burst=20)
        px = poc.simulate_scheduler("proxy_exec", mid_tasks_count=4, mid_burst=20)
        self.assertEqual(pi["high_prio_response_ticks"], px["high_prio_response_ticks"])


if __name__ == "__main__":
    unittest.main()
