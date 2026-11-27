"""Unit tests for LatticeFold Post-Quantum IVC PoC."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd5_latticefold_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestLatticeFoldIVC(unittest.TestCase):
    def test_gadget_decomposition_exact_recomposition(self) -> None:
        rng = random.Random(42)
        w = [[rng.randint(-20, 20) for _ in range(poc.RING_D)] for _ in range(4)]
        limbs = poc.gadget_decompose_vec(w, base=4, num_limbs=3)
        for limb in limbs:
            self.assertLessEqual(poc.vec_inf_norm(limb), 2)
        self.assertEqual(poc.gadget_recompose_vec(limbs, base=4), w)

    def test_latticefold_maintains_binding_and_norm_bound(self) -> None:
        rng = random.Random(99)
        mat_a = poc.sample_ajtai_matrix(2, 4, poc.RING_D, seed=55)
        w0 = [[rng.choice((-1, 0, 1)) for _ in range(poc.RING_D)] for _ in range(4)]
        inst = poc.LatticeInstance(poc.ajtai_commit(mat_a, w0), 64)
        cur_w = w0
        for step in range(8):
            fw = [[rng.choice((-1, 0, 1)) for _ in range(poc.RING_D)] for _ in range(4)]
            finst = poc.LatticeInstance(poc.ajtai_commit(mat_a, fw), 2)
            inst, cur_w, info = poc.latticefold_step(mat_a, inst, cur_w, finst, fw, step=step, sis_limit=64)
            self.assertTrue(poc.verify_opening(mat_a, inst, cur_w))
            self.assertLessEqual(info["folded_norm"], 64)

    def test_soundness_rejects_mismatched_commitment(self) -> None:
        mat_a = poc.sample_ajtai_matrix(2, 4, poc.RING_D, seed=7)
        w0 = [[1] + [0] * (poc.RING_D - 1) for _ in range(4)]
        bad_c = poc.ajtai_commit(mat_a, w0)
        bad_c[0][0] = poc.center_mod(bad_c[0][0] + 1)
        bad_inst = poc.LatticeInstance(bad_c, 64)
        self.assertFalse(poc.verify_opening(mat_a, bad_inst, w0))
        with self.assertRaises(ValueError):
            poc.latticefold_step(mat_a, bad_inst, w0, poc.LatticeInstance(poc.ajtai_commit(mat_a, w0), 2), w0, step=0)


if __name__ == "__main__":
    unittest.main()
