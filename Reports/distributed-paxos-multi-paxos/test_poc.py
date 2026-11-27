"""Unit tests for Masters-Y1 Module 07: Paxos & Multi-Paxos."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("m07_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestPaxos(unittest.TestCase):
    def test_synod_agreement_safety_under_competing_proposer(self) -> None:
        cluster = poc.PaxosCluster(num_nodes=5)
        v1 = cluster.propose_basic_paxos(slot=0, proposer_id=0, value="alpha")
        self.assertEqual(v1, "alpha")
        # Second proposer with higher ballot proposes "beta" -> MUST adopt "alpha"
        v2 = cluster.propose_basic_paxos(slot=0, proposer_id=1, value="beta")
        self.assertEqual(v2, "alpha")
        self.assertEqual(cluster.committed[0], "alpha")

    def test_minority_crash_tolerance_and_majority_loss(self) -> None:
        cluster = poc.PaxosCluster(num_nodes=5)
        cluster.crash_nodes({0, 1})  # 3 alive == quorum
        self.assertEqual(cluster.propose_basic_paxos(1, 2, "survives-f2"), "survives-f2")
        cluster.crash_nodes({0, 1, 2})  # 2 alive < quorum
        self.assertIsNone(cluster.propose_basic_paxos(2, 3, "blocked"))

    def test_multi_paxos_failover_preserves_committed_log(self) -> None:
        cluster = poc.PaxosCluster(num_nodes=5)
        self.assertTrue(cluster.elect_multi_paxos_leader(0))
        for i in range(10):
            self.assertEqual(cluster.propose_multi_paxos(i, f"x-{i}"), f"x-{i}")
        cluster.crash_nodes({0, 4})
        self.assertTrue(cluster.elect_multi_paxos_leader(1))
        for i in range(10, 20):
            self.assertEqual(cluster.propose_multi_paxos(i, f"x-{i}"), f"x-{i}")
        self.assertEqual(len(cluster.committed), 20)
        self.assertEqual(cluster.committed[0], "x-0")
        self.assertEqual(cluster.committed[19], "x-19")


if __name__ == "__main__":
    unittest.main()
