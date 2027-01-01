"""Unit tests for Year 4 Module 09: Parallel Computing & MapReduce."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y4_09_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestParallelMapReduce(unittest.TestCase):
    def test_amdahl_and_gustafson_bounds(self) -> None:
        self.assertAlmostEqual(poc.amdahl_speedup(0.1, 1), 1.0)
        self.assertLess(poc.amdahl_speedup(0.1, 10000), 10.0)
        self.assertGreater(poc.gustafson_speedup(0.1, 64), 50.0)

    def test_communication_cost_makes_speedup_peak(self) -> None:
        self.assertAlmostEqual(
            poc.communication_penalized_speedup(0.1, 16, 0.0), poc.amdahl_speedup(0.1, 16)
        )
        # sqrt(0.9 / 0.009) = 10 processors; run time there is 0.1 + 0.09 + 0.081
        self.assertAlmostEqual(poc.communication_penalized_speedup(0.1, 10, 0.009), 1.0 / 0.271)
        best = max(range(1, 65), key=lambda p: poc.communication_penalized_speedup(0.1, p, 0.009))
        self.assertEqual(best, 10)

    def test_combiner_preserves_exact_output_and_reduces_shuffle(self) -> None:
        shards = poc.make_zipf_corpus(n_shards=4, docs_per_shard=15, seed=7)
        eng = poc.MapReduceEngine(num_reducers=4)
        out1, st1 = eng.run(shards, lambda d: ((w, 1) for w in d.split()), lambda k, vs: sum(vs), use_combiner=False)
        out2, st2 = eng.run(shards, lambda d: ((w, 1) for w in d.split()), lambda k, vs: sum(vs), use_combiner=True)
        self.assertEqual(out1, out2)
        self.assertLess(st2["shuffle_records"], st1["shuffle_records"] / 2)


if __name__ == "__main__":
    unittest.main()
