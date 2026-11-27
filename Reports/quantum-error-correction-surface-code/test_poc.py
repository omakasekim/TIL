"""Unit tests for PhD-Y2: Planar Surface Code & MWPM Decoder."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("qec_surface_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestSurfaceCodeMWPM(unittest.TestCase):
    def test_d3_corrects_every_single_qubit_error(self) -> None:
        code = poc.PlanarSurfaceCode(d=3)
        # Test every single horizontal and vertical data qubit error individually
        for r in range(3):
            for c in range(3):
                h = [[0] * 3 for _ in range(3)]
                v = [[0] * 2 for _ in range(2)]
                h[r][c] = 1
                defects = code.measure_syndrome(h, v)
                corr = code.mwpm_decode_left_crossings(defects)
                err_par = sum(h[row][0] for row in range(3)) & 1
                self.assertEqual(corr ^ err_par, 0, f"Failed to correct H[{r}][{c}]")
        for r in range(2):
            for c in range(2):
                h = [[0] * 3 for _ in range(3)]
                v = [[0] * 2 for _ in range(2)]
                v[r][c] = 1
                defects = code.measure_syndrome(h, v)
                corr = code.mwpm_decode_left_crossings(defects)
                self.assertEqual(corr, 0, f"Failed to correct V[{r}][{c}]")

    def test_d5_corrects_arbitrary_weight_2_errors(self) -> None:
        code = poc.PlanarSurfaceCode(d=5)
        h = [[0] * 5 for _ in range(5)]
        v = [[0] * 4 for _ in range(4)]
        # Inject weight-2 error on row 2, cols 0 and 1 (distance 5 corrects floor((5-1)/2)=2 errors!)
        h[2][0] = 1
        h[2][1] = 1
        defects = code.measure_syndrome(h, v)
        corr = code.mwpm_decode_left_crossings(defects)
        self.assertEqual(corr ^ 1, 0)

    def test_sub_threshold_d7_beats_d3(self) -> None:
        rng3 = random.Random(99)
        rng7 = random.Random(99)
        c3 = poc.PlanarSurfaceCode(3)
        c7 = poc.PlanarSurfaceCode(7)
        e3 = sum(1 for _ in range(400) if c3.run_trial(0.04, rng3))
        e7 = sum(1 for _ in range(400) if c7.run_trial(0.04, rng7))
        self.assertLess(e7, e3)


if __name__ == "__main__":
    unittest.main()
