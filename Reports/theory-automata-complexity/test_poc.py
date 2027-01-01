"""Unit tests for Year 3-4 Module 04: Automata & Complexity."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y34_04_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestYear34Theory(unittest.TestCase):
    def test_hopcroft_minimizes_mod3_dfa_to_3_states(self) -> None:
        raw = poc.build_redundant_mod3_dfa(clones=4)
        minimal = poc.hopcroft_minimize(raw)
        self.assertEqual(len(minimal.states), 3)
        for v in range(1, 64):
            self.assertEqual(minimal.accepts(bin(v)[2:]), v % 3 == 0)

    def test_hopcroft_gives_the_minimal_dfa_with_unreachable_states(self) -> None:
        def myhill_nerode_classes(dfa: object) -> int:
            reach, stack = {dfa.start}, [dfa.start]
            while stack:
                q = stack.pop()
                for ch in dfa.alphabet:
                    if dfa.trans[(q, ch)] not in reach:
                        reach.add(dfa.trans[(q, ch)])
                        stack.append(dfa.trans[(q, ch)])
            classes = {q: int(q in dfa.accept) for q in reach}
            for _ in reach:
                classes = {q: (classes[q], classes[dfa.trans[(q, "a")]], classes[dfa.trans[(q, "b")]]) for q in reach}
                ids = {sig: i for i, sig in enumerate(set(classes.values()))}
                classes = {q: ids[sig] for q, sig in classes.items()}
            return len(set(classes.values()))

        rng = random.Random(9)
        for _ in range(200):
            n = rng.randint(1, 8)
            trans = {(q, ch): rng.randrange(n) for q in range(n) for ch in "ab"}
            accept = {q for q in range(n) if rng.random() < 0.4}
            dfa = poc.Dfa(set(range(n)), {"a", "b"}, rng.randrange(n), accept, trans)
            minimal = poc.hopcroft_minimize(dfa)
            self.assertEqual(len(minimal.states), myhill_nerode_classes(dfa))
            for _ in range(20):
                word = "".join(rng.choice("ab") for _ in range(rng.randint(0, 10)))
                self.assertEqual(minimal.accepts(word), dfa.accepts(word))

    def test_3sat_search_effort_grows_with_every_size(self) -> None:
        _, _, nodes = poc.sat_scaling([12, 18, 24, 30])
        self.assertEqual(nodes, sorted(set(nodes)))
        self.assertGreater(nodes[-1], 3.0 * nodes[0])

    def test_2sat_sat_and_unsat(self) -> None:
        self.assertTrue(poc.solve_2sat(2, [(1, 2), (-1, 2)]))
        self.assertFalse(poc.solve_2sat(1, [(1, 1), (-1, -1)]))

    def test_3sat_dpll_correctness(self) -> None:
        sat, _ = poc.solve_3sat_dpll(3, [[1, 2, 3], [-1, 2, 3], [1, -2, 3]])
        self.assertTrue(sat)
        unsat, _ = poc.solve_3sat_dpll(1, [[1, 1, 1], [-1, -1, -1]])
        self.assertFalse(unsat)


if __name__ == "__main__":
    unittest.main()
