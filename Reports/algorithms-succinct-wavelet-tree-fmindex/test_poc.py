"""Unit tests for Master's Year 2: Succinct Wavelet Tree & FM-Index."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("fmindex_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestWaveletFMIndex(unittest.TestCase):
    def test_fmindex_exact_count_on_banana_and_dna(self) -> None:
        fmi = poc.FMIndex("banana")
        self.assertEqual(fmi.count("ana")[0], 2)
        self.assertEqual(fmi.count("ban")[0], 1)
        self.assertEqual(fmi.count("xyz")[0], 0)

        dna = poc.generate_dna(1024, seed=13)
        fmi_dna = poc.FMIndex(dna)
        for pat in ("ACGT", "AAAA", dna[100:108]):
            expected = sum(1 for i in range(len(dna) - len(pat) + 1) if dna[i : i + len(pat)] == pat)
            self.assertEqual(fmi_dna.count(pat)[0], expected)

    def test_fmindex_is_much_smaller_than_suffix_array(self) -> None:
        dna = poc.generate_dna(2048, seed=7)
        fmi = poc.FMIndex(dna)
        self.assertLess(fmi.memory_bytes() * 8, len(dna) * 5)


if __name__ == "__main__":
    unittest.main()
