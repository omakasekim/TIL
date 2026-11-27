"""Unit tests for Master's Year 2: TLA+ Explicit-State Model Checking (BFS & Symmetry)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("tla_bfs_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestTLAModelChecker(unittest.TestCase):
    def test_broken_mutex_finds_shortest_counterexample(self) -> None:
        res = poc.bfs_model_check(
            "Broken",
            (0, 0, False, False),
            poc.broken_mutex_next,
            lambda s: not (s[0] == 3 and s[1] == 3),
        )
        self.assertFalse(res.invariant_holds)
        self.assertEqual(res.counterexample_len, 4)

    def test_peterson_mutex_verified_across_all_states(self) -> None:
        res = poc.bfs_model_check(
            "Peterson",
            (0, 0, False, False, 0),
            poc.peterson_next,
            lambda s: not (s[0] == 3 and s[1] == 3),
        )
        self.assertTrue(res.invariant_holds)
        self.assertGreater(res.states_explored, 15)

    def test_symmetry_reduction_collapses_state_space(self) -> None:
        init = (False, (0, 0, 0, 0, 0))
        r_full = poc.bfs_model_check("Full", init, poc.nproc_lock_next, poc.nproc_mutex_inv, None)
        r_sym = poc.bfs_model_check("Sym", init, poc.nproc_lock_next, poc.nproc_mutex_inv, poc.nproc_symmetry_canon)
        self.assertTrue(r_full.invariant_holds and r_sym.invariant_holds)
        self.assertGreater(r_full.states_explored / r_sym.states_explored, 10.0)


if __name__ == "__main__":
    unittest.main()
