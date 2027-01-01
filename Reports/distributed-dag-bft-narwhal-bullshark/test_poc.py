"""Unit tests for PhD-Y2: DAG-Based BFT Consensus (Narwhal + Bullshark)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("dist_bullshark_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestNarwhalBullshark(unittest.TestCase):
    def test_fault_free_and_byzantine_safety_agreement(self) -> None:
        res_clean = poc.simulate_narwhal_bullshark(n=7, rounds=16, byzantine_silent=0)
        self.assertTrue(res_clean["safety_verified"])
        self.assertGreater(res_clean["committed_vertices"], 80)

        res_fault = poc.simulate_narwhal_bullshark(n=7, rounds=16, byzantine_silent=2)
        self.assertTrue(res_fault["safety_verified"])
        self.assertGreater(res_fault["committed_vertices"], 40)

    def test_vertex_rejected_without_quorum_parents(self) -> None:
        nd = poc.BullsharkNode(node_id=0, n=4)  # f=1, quorum=3
        for i in range(4):
            nd.add_vertex(poc.DAGVertex((0, i), 0, i, (), 10))
        bad_v = poc.DAGVertex((1, 0), 1, 0, ((0, 0), (0, 1)), 10)  # only 2 < 3 parents
        self.assertFalse(nd.add_vertex(bad_v))


    def test_quorum_counts_distinct_parents_of_the_previous_round(self) -> None:
        nd = poc.BullsharkNode(node_id=0, n=4)  # f=1, quorum=3
        for i in range(4):
            nd.add_vertex(poc.DAGVertex((0, i), 0, i, (), 10))
        repeated = poc.DAGVertex((1, 0), 1, 0, ((0, 0), (0, 0), (0, 0)), 10)
        self.assertFalse(nd.add_vertex(repeated))
        skips_a_round = poc.DAGVertex((2, 0), 2, 0, ((0, 0), (0, 1), (0, 2)), 10)
        self.assertFalse(nd.add_vertex(skips_a_round))
        self.assertTrue(nd.add_vertex(poc.DAGVertex((1, 0), 1, 0, ((0, 0), (0, 1), (0, 2)), 10)))


if __name__ == "__main__":
    unittest.main()
