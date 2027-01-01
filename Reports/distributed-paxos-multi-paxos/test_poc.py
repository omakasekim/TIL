"""Unit tests for Masters-Y1 Module 07: Paxos & Multi-Paxos."""

from __future__ import annotations

import importlib.util
import random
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

    def test_leader_keeps_one_value_per_slot_and_ballot(self) -> None:
        cluster = poc.PaxosCluster(num_nodes=5)
        self.assertTrue(cluster.elect_multi_paxos_leader(0))
        cluster.crash_nodes({2, 3, 4})  # only nodes 0 and 1 accept "a"
        self.assertIsNone(cluster.propose_multi_paxos(0, "a"))
        cluster.crash_nodes({1})
        # Sending "b" under the same ballot could let two values be chosen: "a" must win
        self.assertEqual(cluster.propose_multi_paxos(0, "b"), "a")
        cluster.crash_nodes({0})
        self.assertTrue(cluster.elect_multi_paxos_leader(1))
        self.assertEqual(cluster.committed[0], "a")

    def test_crashed_leader_cannot_commit(self) -> None:
        cluster = poc.PaxosCluster(num_nodes=5)
        self.assertTrue(cluster.elect_multi_paxos_leader(0))
        cluster.crash_nodes({0})
        self.assertIsNone(cluster.propose_multi_paxos(0, "z"))
        self.assertFalse(cluster.elect_multi_paxos_leader(0))
        self.assertEqual(cluster.committed, {})

    def test_random_crashes_never_change_a_committed_slot(self) -> None:
        for seed in range(300):
            rng = random.Random(seed)
            cluster = poc.PaxosCluster(num_nodes=rng.choice([3, 5]))
            chosen = {}
            for step in range(25):
                cluster.crash_nodes({i for i in range(cluster.num_nodes) if rng.random() < 0.35})
                roll, slot = rng.random(), rng.randrange(3)
                if roll < 0.3:
                    cluster.elect_multi_paxos_leader(rng.randrange(cluster.num_nodes))
                elif roll < 0.7 and cluster._leader_ballot is not None:
                    cluster.propose_multi_paxos(slot, f"m{step}")
                else:
                    cluster.propose_basic_paxos(slot, rng.randrange(cluster.num_nodes), f"b{step}")
                for s, value in cluster.committed.items():
                    self.assertEqual(chosen.setdefault(s, value), value)


if __name__ == "__main__":
    unittest.main()
