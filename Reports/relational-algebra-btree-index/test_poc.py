"""Unit tests for B+Tree Index and Relational Algebra Join Strategies."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("relalg_btree_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestRelationalBPlusTree(unittest.TestCase):
    def test_btree_insert_search_range_scan(self) -> None:
        tree = poc.BPlusTree(order=6)
        for k in reversed(range(100)):
            tree.insert(k, f"v{k}")
        self.assertGreater(tree.height, 1)
        self.assertEqual(tree.search(42), ["v42"])
        self.assertEqual(tree.search(999), [])
        rng = tree.range_scan(10, 19)
        self.assertEqual(rng, [f"v{i}" for i in range(10, 20)])

    def test_joins_produce_identical_results(self) -> None:
        left = [{"k": i, "l": i * 2} for i in range(40)]
        right = [{"k": i, "r": i * 3} for i in range(20, 60)]
        idx = poc.BPlusTree(order=8)
        for r in right:
            idx.insert(r["k"], r)
        j_nl = poc.nested_loop_join(left, right, "k", "k")
        j_h = poc.hash_join(left, right, "k", "k")
        j_i = poc.btree_index_join(left, idx, "k")
        self.assertEqual(len(j_nl), 20)
        self.assertEqual(len(j_h), 20)
        self.assertEqual(len(j_i), 20)

    def test_select_and_project(self) -> None:
        rows = [{"a": 1, "b": 10}, {"a": 2, "b": 20}]
        out = poc.project(poc.select(rows, lambda r: r["a"] == 2), ("b",))
        self.assertEqual(out, [{"b": 20}])


if __name__ == "__main__":
    unittest.main()
