"""Unit tests for Master's Year 2: Adaptive Radix Tree (ART) vs. Fixed-256 Trie."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("art_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestAdaptiveRadixTree(unittest.TestCase):
    def test_insert_lookup_and_node_growth(self) -> None:
        art = poc.AdaptiveRadixTree()
        keys = [i.to_bytes(4, "big") for i in range(600)]
        for i, k in enumerate(keys):
            art.insert(k, i)
        for i in (0, 1, 255, 256, 599):
            val, _ = art.lookup(keys[i])
            self.assertEqual(val, i)
        self.assertIsNone(art.lookup((9999).to_bytes(4, "big"))[0])
        st = art.stats()
        self.assertGreater(st["Node256"], 0)

    def test_art_vastly_smaller_than_fixed_trie_on_url_prefixes(self) -> None:
        wl = poc.generate_workloads(n=500, seed=5)["URL Prefixes"]
        art = poc.AdaptiveRadixTree()
        trie = poc.FixedTrie256()
        for i, k in enumerate(wl):
            art.insert(k, i)
            trie.insert(k, i)
        self.assertLess(art.stats()["total_bytes"] * 20, trie.memory_bytes())


    def test_key_that_is_a_prefix_of_another_is_refused_without_damage(self) -> None:
        for tree_type in (poc.AdaptiveRadixTree, poc.FixedTrie256):
            for keys, bad in (([b"ab"], b"a"), ([b"a"], b"ab"), ([b"abcx", b"abcy"], b"ab"), ([b"abcx", b"abcy"], b"abc")):
                tree = tree_type()
                for i, k in enumerate(keys):
                    tree.insert(k, i)
                with self.assertRaises(ValueError):
                    tree.insert(bad, 99)
                if tree_type is poc.AdaptiveRadixTree:
                    self.assertEqual([tree.lookup(k)[0] for k in keys], list(range(len(keys))))


if __name__ == "__main__":
    unittest.main()
