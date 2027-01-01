"""Unit tests for Graduate Module 02: Raft Consensus, Vector Clocks & Consistent Hashing."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("g02_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestGraduateDistributed(unittest.TestCase):
    def test_raft_fences_minority_leader_and_preserves_safety(self) -> None:
        c = poc.RaftCluster(5)
        self.assertTrue(c.elect_leader(0))
        self.assertTrue(c.append_command(0, "k=1"))
        c.partitioned = {0, 1}
        self.assertFalse(c.append_command(0, "k=stale"))
        self.assertTrue(c.elect_leader(2))
        self.assertTrue(c.append_command(2, "k=2"))
        c.partitioned = set()
        self.assertTrue(c.append_command(2, "k=3"))
        ok, _ = c.verify_safety_invariants()
        self.assertTrue(ok)
        self.assertEqual(c.nodes[0].role, "FOLLOWER")

    def test_vector_clock_relations(self) -> None:
        self.assertEqual(poc.vc_compare({"A": 1, "B": 0}, {"A": 2, "B": 1}), "BEFORE")
        self.assertEqual(poc.vc_compare({"A": 2, "B": 0}, {"A": 1, "B": 1}), "CONCURRENT")
        self.assertEqual(poc.vc_compare({"A": 2, "B": 2}, {"A": 2, "B": 1}), "AFTER")

    def test_consistent_hashing_low_migration_and_skew(self) -> None:
        res = poc.bench_rebalance(num_keys=5000, n_nodes=8)
        self.assertLess(res["ring_v128"]["moved_pct"], 20.0)
        self.assertGreater(res["naive_modulo"]["moved_pct"], 75.0)
        self.assertLess(res["ring_v128"]["std_dev_pct"], res["ring_v1"]["std_dev_pct"])

    def test_modulo_load_spread_is_measured(self) -> None:
        res = poc.bench_rebalance(num_keys=5000, n_nodes=8)
        counts = [0] * 9
        for i in range(5000):
            counts[poc._hash32(f"obj:{i}") % 9] += 1
        mean = 5000 / 9
        expected = (sum((c - mean) ** 2 for c in counts) / 9) ** 0.5 / mean * 100.0
        self.assertGreater(expected, 0.5)
        self.assertAlmostEqual(res["naive_modulo"]["std_dev_pct"], expected, places=2)

    def test_readme_commands_point_at_this_folder(self) -> None:
        folder = Path(__file__).resolve().parent
        commands = [ln for ln in (folder / "README.md").read_text(encoding="utf-8").splitlines() if ln.startswith("python3 ")]
        self.assertEqual(len(commands), 2)
        for line in commands:
            self.assertIn(f"Reports/{folder.name}", line)


if __name__ == "__main__":
    unittest.main()
