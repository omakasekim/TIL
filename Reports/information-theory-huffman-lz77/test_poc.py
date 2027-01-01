"""Unit tests for Shannon Entropy, Huffman Coding, and LZ77 Compression."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("info_theory_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestInformationTheory(unittest.TestCase):
    def test_huffman_within_one_bit_of_shannon_entropy(self) -> None:
        data = b"aaaaabbbbcccdde" * 50
        h = poc.shannon_entropy(data)
        bits, root = poc.huffman_encode(data)
        self.assertEqual(poc.huffman_decode(bits, root), data)
        bps = len(bits) / len(data)
        self.assertGreaterEqual(bps, h - 1e-9)
        self.assertLess(bps, h + 1.0)

    def test_lz77_lossless_roundtrip_and_compression(self) -> None:
        data = b"GET /api/v1/users HTTP/1.1\r\n" * 30
        toks = poc.lz77_compress(data)
        self.assertEqual(poc.lz77_decompress(toks), data)
        self.assertLess(poc.lz77_bit_length(toks), len(data) * 4)

    def test_empty_input_roundtrips(self) -> None:
        bits, root = poc.huffman_encode(b"")
        self.assertEqual((bits, poc.huffman_decode(bits, root)), ("", b""))
        self.assertEqual(poc.lz77_decompress(poc.lz77_compress(b"")), b"")


if __name__ == "__main__":
    unittest.main()
