"""Unit tests for KMP, Boyer-Moore-Horspool, and Levenshtein Edit Distance."""

from __future__ import annotations

import importlib.util
import random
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

    def test_empty_pattern_matches_everywhere(self) -> None:
        for text in ("", "abc"):
            expected = list(range(len(text) + 1))
            self.assertEqual(poc.match_naive(text, "")[0], expected)
            self.assertEqual(poc.match_kmp(text, "")[0], expected)
            self.assertEqual(poc.match_bmh(text, "")[0], expected)

    def test_edit_script_is_optimal_and_turns_a_into_b(self) -> None:
        rng = random.Random(5)
        pairs = [("kitten", "sitting"), ("", "abc"), ("abc", ""), ("", "")]
        pairs += [tuple("".join(rng.choice("abc") for _ in range(rng.randrange(9))) for _ in range(2)) for _ in range(200)]
        for a, b in pairs:
            script = poc.edit_script(a, b)
            self.assertEqual("".join(x for _, x, _ in script), a)
            self.assertEqual("".join(y for _, _, y in script), b)
            self.assertTrue(all((op == "keep") == (x == y) for op, x, y in script))
            self.assertEqual(sum(op != "keep" for op, _, _ in script), poc.edit_distance_full(a, b)[0])


if __name__ == "__main__":
    unittest.main()
