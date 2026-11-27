"""Unit tests for Property-Based Testing Engine, Shrinking, and Mutation Harness."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("pbt_mut_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestPropertyTesting(unittest.TestCase):
    def test_reference_sort_passes_all_invariants(self) -> None:
        res = poc.check_property(poc.sort_invariants(poc.ref_sort), trials=150, seed=1)
        self.assertTrue(res.passed)

    def test_dedup_mutant_shrinks_to_minimal_pair(self) -> None:
        mutants = poc.make_mutants()
        res = poc.check_property(poc.sort_invariants(mutants["m2_dedup_elements"]), trials=150, seed=42)
        self.assertFalse(res.passed)
        self.assertEqual(res.shrunk_counterexample, [0, 0])

    def test_property_suite_kills_more_mutants_than_examples(self) -> None:
        mutants = poc.make_mutants()
        ex_k = sum(not poc.run_example_suite(fn) for fn in mutants.values())
        pb_k = sum(not poc.check_property(poc.sort_invariants(fn), trials=120, seed=42).passed for fn in mutants.values())
        self.assertEqual(pb_k, len(mutants))
        self.assertGreater(pb_k, ex_k)


if __name__ == "__main__":
    unittest.main()
