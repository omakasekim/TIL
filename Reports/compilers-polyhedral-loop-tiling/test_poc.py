"""Unit tests for Master's Year 2: Polyhedral Loop Tiling & Cache Locality."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("poly_tile_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestPolyhedralLoopTiling(unittest.TestCase):
    def test_dependence_legality_checker(self) -> None:
        self.assertTrue(poc.is_tiling_legal([(0, 0, 1), (1, 0, 0)]))
        self.assertFalse(poc.is_tiling_legal([(1, -1)]))

    def test_tiled_gemm_exact_equivalence_and_fewer_misses(self) -> None:
        rng = random.Random(12)
        n = 32
        a = [rng.uniform(-1, 1) for _ in range(n * n)]
        b = [rng.uniform(-1, 1) for _ in range(n * n)]
        c1, c2 = poc.LRUCacheSim(4096), poc.LRUCacheSim(4096)
        out1 = poc.gemm_ijk(a, b, n, c1)
        out2 = poc.gemm_tiled(a, b, n, tile=8, cache=c2)
        diff = max(abs(x - y) for x, y in zip(out1, out2))
        self.assertLess(diff, 1e-11)
        self.assertLess(c2.misses * 3, c1.misses)


if __name__ == "__main__":
    unittest.main()
