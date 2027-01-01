"""Unit tests for Master's Year 2: Learned Indexes (2-Stage RMI) vs. B+Tree."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("rmi_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestLearnedIndexRMI(unittest.TestCase):
    def test_exact_lookup_equivalence_and_missing_keys(self) -> None:
        keys = [i * 17 + (i % 5) for i in range(1000)]
        rmi = poc.TwoStageRMI(keys, num_leaf_models=32)
        bt = poc.BPlusTreeIndex(keys, fanout=32)
        for idx in (0, 1, 123, 500, 999):
            r_pos, _ = rmi.lookup(keys[idx])
            b_pos, _ = bt.lookup(keys[idx])
            self.assertEqual(r_pos, idx)
            self.assertEqual(b_pos, idx)
        self.assertEqual(rmi.lookup(-5)[0], -1)
        self.assertEqual(rmi.lookup(999_999)[0], -1)

    def test_rmi_smaller_footprint_and_fewer_comparisons_on_uniform(self) -> None:
        datasets = poc.generate_datasets(n=4096, seed=7)
        keys = datasets["Uniform"]
        rmi = poc.TwoStageRMI(keys, num_leaf_models=64)
        bt = poc.BPlusTreeIndex(keys, fanout=32)
        self.assertLess(rmi.memory_bytes(), bt.memory_bytes())
        r_tot = sum(rmi.lookup(keys[i])[1] for i in range(0, len(keys), 16))
        b_tot = sum(bt.lookup(keys[i])[1] for i in range(0, len(keys), 16))
        self.assertLess(r_tot, b_tot)


    def test_btree_size_counts_every_child_pointer_once(self) -> None:
        # 8,192 keys: 256 leaf pages, 8 inner nodes, 1 root -> 256 + 8 separator entries of 16 bytes
        bt = poc.BPlusTreeIndex(list(range(8192)), fanout=32)
        self.assertEqual(bt.memory_bytes(), (256 + 8) * 16)

    def test_lognormal_keys_keep_their_long_tail(self) -> None:
        keys = poc.generate_datasets(n=4096, seed=7)["Lognormal"]
        self.assertEqual(len(keys), 4096)
        # For a lognormal with sigma 0.8 the top 1% starts near 6 times the median
        self.assertGreater(keys[-1], 6 * keys[len(keys) // 2])


if __name__ == "__main__":
    unittest.main()
