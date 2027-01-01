"""Unit tests for Master's Year 2: SWIM Gossip & Failure Detection."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("swim_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestSWIMGossip(unittest.TestCase):
    def test_swim_has_constant_per_node_load_and_logarithmic_dissemination(self) -> None:
        r32 = poc.simulate_swim_gossip(32, k_indirect=3, packet_loss=0.05, seed=10)
        r256 = poc.simulate_swim_gossip(256, k_indirect=3, packet_loss=0.05, seed=10)
        # Per-node load remains O(1) (< 6 msgs/node/period) even at N=256
        self.assertLess(r256["swim_msgs_per_node"], 6.0)
        self.assertGreater(r256["all_to_all_msgs_per_node"], 500.0)
        # Dissemination completes in O(log N) rounds
        self.assertLessEqual(r32["dissemination_rounds"], 15.0)
        self.assertLessEqual(r256["dissemination_rounds"], 20.0)

    def test_indirect_probing_slashes_false_positives(self) -> None:
        res = poc.simulate_swim_gossip(128, k_indirect=3, packet_loss=0.08, seed=7)
        self.assertGreater(res["fp_direct_only"], 10.0)
        self.assertLess(res["fp_with_indirect"], res["fp_direct_only"] * 0.2)

    def test_suspicion_spares_live_nodes_and_still_finds_the_crash(self) -> None:
        for seed in (1, 2, 3):
            hasty = poc.simulate_suspicion(48, suspicion_periods=0, periods=40, seed=seed)
            patient = poc.simulate_suspicion(48, suspicion_periods=12, periods=40, seed=seed)
            self.assertGreater(hasty["live_nodes_declared_dead"], 20.0)
            self.assertEqual(patient["live_nodes_declared_dead"], 0.0)
            self.assertGreater(patient["crash_known_by_all_period"], hasty["crash_known_by_all_period"])


if __name__ == "__main__":
    unittest.main()
