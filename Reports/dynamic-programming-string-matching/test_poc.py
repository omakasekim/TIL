"""Unit tests for KMP, Boyer-Moore-Horspool, and Levenshtein Edit Distance."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("dp_string_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestStringMatchingAndDP(unittest.TestCase):
    def test_all_matchers_agree_on_overlapping_hits(self) -> None:
        text = "ababaababa"
        pat = "aba"
        h1, _ = poc.match_naive(text, pat)
        h2, _ = poc.match_kmp(text, pat)
        h3, _ = poc.match_bmh(text, pat)
        self.assertEqual(h1, [0, 2, 5, 7])
        self.assertEqual(h2, h1)
        self.assertEqual(h3, h1)

    def test_kmp_beats_naive_on_repetitive_input(self) -> None:
        text = ("a" * 20 + "b") * 25
        pat = "a" * 19 + "b"
        _, c_naive = poc.match_naive(text, pat)
        _, c_kmp = poc.match_kmp(text, pat)
        self.assertLess(c_kmp, c_naive / 3)

    def test_edit_distance_exact_and_space_reduction(self) -> None:
        d1, c1 = poc.edit_distance_full("kitten", "sitting")
        d2, c2 = poc.edit_distance_linear_space("kitten", "sitting")
        self.assertEqual(d1, 3)
        self.assertEqual(d2, 3)
        self.assertLess(c2, c1)


if __name__ == "__main__":
    unittest.main()
