"""Unit tests for PhD-Y2: Planar Surface Code & MWPM Decoder."""

from __future__ import annotations

import functools
import importlib.util
import itertools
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

    def test_decoder_returns_a_minimum_weight_correction_for_many_defects(self) -> None:
        # Independent check: exact memoised matching over defect sets with more than 12 defects.
        def min_weight(code: object, pts: tuple, left: int) -> int:
            @functools.lru_cache(maxsize=None)
            def best(rest: tuple, par: int) -> int:
                if not rest:
                    return 0 if par == 0 else 10**6
                (r, c), tail = rest[0], rest[1:]
                out = min(c + 1 + best(tail, par ^ 1), code.d - 1 - c + best(tail, par))
                for k, (r2, c2) in enumerate(tail):
                    dist = abs(r - r2) + abs(c - c2)
                    out = min(out, dist + best(tail[:k] + tail[k + 1 :], par))
                return out

            return best(pts, left)

        code = poc.PlanarSurfaceCode(7)
        rng = random.Random(3)
        checked = 0
        while checked < 25:
            defects = code.measure_syndrome(*code.sample_errors(0.08, rng))
            if len(defects) != 13:
                continue
            checked += 1
            got = code.mwpm_decode_left_crossings(defects)
            weights = [min_weight(code, tuple(defects), side) for side in (0, 1)]
            self.assertEqual(weights[got], min(weights))

    def test_column_decoder_corrects_every_weight_2_error_on_d5(self) -> None:
        code = poc.PlanarSurfaceCode(5)
        qubits = [("h", r, c) for r in range(5) for c in range(5)]
        qubits += [("v", r, c) for r in range(4) for c in range(4)]
        for pair in itertools.combinations(qubits, 2):
            h = [[0] * 5 for _ in range(5)]
            v = [[0] * 4 for _ in range(4)]
            for kind, r, c in pair:
                (h if kind == "h" else v)[r][c] = 1
            defects = code.measure_syndrome(h, v)
            err_par = sum(row[0] for row in h) % 2
            self.assertEqual(code.mwpm_decode_left_crossings(defects), err_par)
            self.assertEqual(code._lattice_decode_left_crossings(defects), err_par)


if __name__ == "__main__":
    unittest.main()
