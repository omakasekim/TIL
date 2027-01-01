"""Unit tests for EPaxos Leaderless Consensus & Dependency Graph Execution PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_epaxos_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestEPaxos(unittest.TestCase):
    def test_tarjan_scc_breaks_mutual_dependency_cycles_deterministically(self) -> None:
        c1 = poc.CommandInstance((0, 1), "k", seq=2, deps={(1, 1)})
        c2 = poc.CommandInstance((1, 1), "k", seq=1, deps={(0, 1)})
        c3 = poc.CommandInstance((2, 1), "k", seq=3, deps={(0, 1), (1, 1)})
        order1 = poc.execute_dependency_graph({c1.cmd_id: c1, c2.cmd_id: c2, c3.cmd_id: c3})
        order2 = poc.execute_dependency_graph({c3.cmd_id: c3, c1.cmd_id: c1, c2.cmd_id: c2})
        self.assertEqual(order1, order2)
        # c2 (seq=1) and c1 (seq=2) form an SCC executed before c3 (which depends on them)
        self.assertEqual(order1, [(1, 1), (0, 1), (2, 1)])

    def test_epaxos_outperforms_multipaxos_at_low_conflict(self) -> None:
        r0 = poc.simulate_workload(0.0, n_cmds=150, seed=10)
        r50 = poc.simulate_workload(0.50, n_cmds=150, seed=10)
        self.assertTrue(r0["deterministic_order_verified"])
        self.assertEqual(r0["fast_path_pct"], 100.0)
        self.assertLess(r0["epaxos_avg_ms"], r0["multipaxos_avg_ms"])
        self.assertLess(r50["fast_path_pct"], r0["fast_path_pct"])


    def test_long_dependency_chain_on_a_hot_key(self) -> None:
        # Command i depends on command i-1; the newest one is visited first
        n = 5000
        chain = {}
        for i in range(n):
            cid = (0, n - i)
            chain[cid] = poc.CommandInstance(cid, "hot", seq=i + 1, deps={(0, n - i + 1)} if i else set())
        self.assertEqual(poc.execute_dependency_graph(chain), [(0, n - i) for i in range(n)])

    def test_slow_path_only_with_a_command_to_race_against(self) -> None:
        # With this seed only the first command on the hot key draws a race, and nothing came before it
        res = poc.simulate_workload(0.05, n_cmds=20, seed=1)
        self.assertEqual(res["fast_path_pct"], 100.0)


if __name__ == "__main__":
    unittest.main()
