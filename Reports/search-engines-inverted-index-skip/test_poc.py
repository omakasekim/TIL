"""Unit tests for Year 4 Module 18: Inverted Index & Skip Pointers."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y4_18_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestInvertedIndexSkip(unittest.TestCase):
    def test_vbyte_delta_exact_roundtrip_and_compression(self) -> None:
        rng = random.Random(11)
        docs = sorted(rng.sample(range(50_000), 5_000))
        enc = poc.vbyte_encode_gaps(docs)
        self.assertEqual(poc.vbyte_decode_gaps(enc), docs)
        self.assertLess(len(enc), len(docs) * 4)

    def test_skip_intersection_matches_linear_and_saves_work(self) -> None:
        rng = random.Random(22)
        a = sorted(rng.sample(range(100_000), 10_000))
        b = sorted(rng.sample(range(100_000), 25))
        out_lin, c_lin = poc.intersect_linear(a, b)
        out_sk, c_sk = poc.intersect_with_skips(poc.SkipPostingsList(a), poc.SkipPostingsList(b))
        self.assertEqual(out_lin, out_sk)
        self.assertLess(c_sk, c_lin / 3)

    def test_every_docid_comparison_is_counted(self) -> None:
        class CountingInt(int):
            """Logs each merge step (==) and each skip-target probe (> or <=)."""

            seen: list[tuple[int, int]] = []

            def __eq__(self, other: object) -> bool:
                CountingInt.seen.append((int(self), int(other)))
                return int(self) == int(other)

            def __gt__(self, other: int) -> bool:
                CountingInt.seen.append((int(self), int(other)))
                return int(self) > int(other)

            def __le__(self, other: int) -> bool:
                CountingInt.seen.append((int(self), int(other)))
                return int(self) <= int(other)

            __hash__ = int.__hash__

        rng = random.Random(5)
        for rare_len in (400, 20):
            a = [CountingInt(x) for x in sorted(rng.sample(range(5_000), 1_000))]
            b = [CountingInt(x) for x in sorted(rng.sample(range(5_000), rare_len))]
            CountingInt.seen = []
            _, comps = poc.intersect_with_skips(poc.SkipPostingsList(a), poc.SkipPostingsList(b))
            self.assertEqual(comps, len(CountingInt.seen))


if __name__ == "__main__":
    unittest.main()
