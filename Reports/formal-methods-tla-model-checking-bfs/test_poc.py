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

    def test_deadlock_states_are_reported(self) -> None:
        # Flags without a turn variable: both processes set their flag, then wait for ever
        def naive_next(state):
            pcs, flags = state[:2], state[2:]
            out = []
            for i in (0, 1):
                pc, fl = list(pcs), list(flags)
                if pc[i] == 0:
                    pc[i], fl[i] = 1, True
                elif pc[i] == 1 and not flags[1 - i]:
                    pc[i] = 3
                elif pc[i] == 3:
                    pc[i], fl[i] = 0, False
                else:
                    continue
                out.append((f"P{i}", tuple(pc + fl)))
            return out

        naive = poc.bfs_model_check("Naive", (0, 0, False, False), naive_next, lambda s: s[:2] != (3, 3))
        self.assertTrue(naive.invariant_holds)
        self.assertEqual(naive.deadlock_states, 1)
        peterson = poc.bfs_model_check("Peterson", (0, 0, False, False, 0), poc.peterson_next, lambda s: s[:2] != (3, 3))
        self.assertEqual(peterson.deadlock_states, 0)
        self.assertEqual((peterson.states_explored, peterson.transitions_explored), (20, 34))

    def test_symmetric_counterexample_is_a_real_execution(self) -> None:
        res = poc.bfs_model_check(
            "Sym",
            (False, (0, 0, 0)),
            poc.nproc_lock_next,
            lambda s: not (2 in s[1] and 1 in s[1]),
            poc.nproc_symmetry_canon,
        )
        self.assertFalse(res.invariant_holds)
        state = (False, (0, 0, 0))
        for line in res.counterexample[1:]:
            action, _, shown = line.partition(" -> ")
            state = dict(poc.nproc_lock_next(state))[action]
            self.assertEqual(str(state), shown)


if __name__ == "__main__":
    unittest.main()
