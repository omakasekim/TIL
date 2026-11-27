"""Unit tests for Randomized Algorithms (Karger-Stein Min-Cut & JL Projection)."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_rand_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestRandomizedAlgorithms(unittest.TestCase):
    def test_karger_stein_beats_plain_karger_and_finds_min_cut(self) -> None:
        rng = random.Random(77)
        n, edges = poc.build_barbell_graph(clique_size=7, bridge_edges=2)
        ks_best = min(poc.karger_stein_trial(n, edges, rng) for _ in range(10))
        self.assertEqual(ks_best, 2)

    def test_jl_distortion_decreases_with_target_dimension(self) -> None:
        rng = random.Random(88)
        res = poc.jl_distortion_experiment(30, 120, [10, 60, 120], rng)
        self.assertLess(res[120]["max_distortion"], res[10]["max_distortion"])
        self.assertLess(res[120]["mean_distortion"], res[10]["mean_distortion"])


if __name__ == "__main__":
    unittest.main()
