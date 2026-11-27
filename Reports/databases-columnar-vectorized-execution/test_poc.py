"""Unit tests for Masters-Y1 Module 11: Columnar Storage & Vectorized Execution."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("m11_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestColumnarVectorized(unittest.TestCase):
    def test_volcano_and_vectorized_produce_identical_aggregates(self) -> None:
        rows, col = poc.generate_dataset(8000, seed=7)
        v_sum, v_calls, _ = poc.run_volcano_query(rows, target_region=2, min_qty=8)
        c_sum, c_calls, _ = poc.run_vectorized_query(col, target_region=2, min_qty=8, batch_size=512)
        self.assertAlmostEqual(v_sum, c_sum, places=2)
        self.assertLess(c_calls, v_calls / 100.0)

    def test_rle_encode_roundtrip_length(self) -> None:
        seq = [1, 1, 1, 2, 2, 5, 5, 5, 5]
        runs = poc.rle_encode(seq)
        self.assertEqual(runs, [(1, 3), (2, 2), (5, 4)])
        self.assertEqual(sum(cnt for _, cnt in runs), len(seq))

    def test_columnar_compression_achieves_high_ratio(self) -> None:
        _, col = poc.generate_dataset(10_000, seed=3)
        st = poc.measure_storage_bytes(col)
        self.assertGreater(st["compression_ratio"], 5.0)
        self.assertLess(st["columnar_compressed_kb"], st["columnar_raw_kb"])


if __name__ == "__main__":
    unittest.main()
