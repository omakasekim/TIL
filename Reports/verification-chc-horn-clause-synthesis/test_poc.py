"""Unit tests for Constrained Horn Clauses (CHC) & ICE Invariant Synthesis PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_chc_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestCHCSynthesis(unittest.TestCase):
    def test_synthesizes_safe_invariants_and_refutes_unsafe(self) -> None:
        res = poc.run_benchmarks()
        by_name = {r["name"]: r for r in res["benchmarks"]}
        self.assertEqual(by_name["lockstep_eq"]["status"], "SAFE")
        self.assertEqual(by_name["sum_conservation"]["status"], "SAFE")
        self.assertEqual(by_name["bounded_gap"]["status"], "SAFE")
        self.assertEqual(by_name["unsafe_overflow"]["status"], "UNSAFE")

    def test_octagon_provable_program_is_not_given_up(self) -> None:
        # The greedy cover alone gets stuck on this safe program (answer UNKNOWN), although
        # the octagon around the reachable states is an inductive invariant for it.
        bad = {(1, 1), (0, 4), (3, 5)}
        prob = poc.CHCProblem(
            name="two_way_climb",
            domain_x=range(6),
            domain_y=range(6),
            init=lambda s: s == (2, 4),
            step=lambda s: [(s[0] + 2, s[1] + 2), (s[0] - 2, s[1] + 2)],
            bad=lambda s: s in bad,
        )
        self.assertEqual(poc.solve_chc_ice(prob).status, "SAFE")

    def test_unknown_result_does_not_claim_a_counterexample(self) -> None:
        # Reachable points (0,0), (2,1), (4,2) never hit (3,2), but every octagon around
        # them contains it: the program is safe and the solver can only say UNKNOWN.
        prob = poc.CHCProblem(
            name="slope_two_line",
            domain_x=range(6),
            domain_y=range(6),
            init=lambda s: s == (0, 0),
            step=lambda s: [(s[0] + 2, s[1] + 1)],
            bad=lambda s: s == (3, 2),
        )
        res = poc.solve_chc_ice(prob)
        self.assertEqual(res.status, "UNKNOWN")
        self.assertNotIn("Counterexample", res.invariant_str)


if __name__ == "__main__":
    unittest.main()
