"""Unit tests for Year 4 Module 12: BPE Tokenizer & Okapi BM25."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y4_12_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestBPEAndBM25(unittest.TestCase):
    def test_bpe_lossless_roundtrip_and_compression(self) -> None:
        bpe = poc.BPETokenizer()
        bpe.train(poc.CORPUS[:10], num_merges=100)
        text = "register allocation graph coloring linear scan"
        toks = bpe.encode(text)
        self.assertEqual(bpe.decode(toks), text)
        self.assertLess(len(toks), len(text))

    def test_bm25_ranks_relevant_doc_above_keyword_spam(self) -> None:
        eng = poc.RetrievalEngine(poc.CORPUS)
        ranked = eng.rank_bm25("register allocation graph coloring")
        self.assertEqual(ranked[0][0], 0)

    def test_bpe_roundtrip_keeps_case_and_whitespace(self) -> None:
        bpe = poc.BPETokenizer()
        bpe.train(poc.CORPUS[:10], num_merges=100)
        for text in ("Hello World", "two  spaces", " lead and trail ", "tab\there\nnewline", "naïve café", ""):
            self.assertEqual(bpe.decode(bpe.encode(text)), text)
        with self.assertRaises(ValueError):
            bpe.encode("reserved </w> marker")

    def test_raw_tfidf_falls_for_keyword_spam(self) -> None:
        eng = poc.RetrievalEngine(poc.CORPUS)
        query = "register allocation graph coloring"
        self.assertEqual(eng.rank_raw_tfidf(query)[0][0], 10)
        self.assertEqual(eng.rank_bm25(query)[0][0], 0)
        self.assertEqual(eng.rank_tfidf(query)[0][0], 0)


if __name__ == "__main__":
    unittest.main()
