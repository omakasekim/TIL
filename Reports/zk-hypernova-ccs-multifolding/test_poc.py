"""Unit tests for HyperNova CCS & Multi-Folding PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_hypernova_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestHyperNovaCCS(unittest.TestCase):
    def test_degree_3_ccs_multifold_preserves_lccs_invariant(self) -> None:
        struct, z0 = poc.make_ccs_from_degree(degree=3, num_rows=8, seed=42)
        r0 = poc.fiat_shamir_challenge(["test-r0"], struct.s)
        v0 = [poc.mle_eval(poc.mat_vec_mul(M, z0), r0) for M in struct.matrices]
        running = poc.LCCSInstance(u=1, public_io=[z0[0]], r_x=r0, v=v0, commitment=poc.commit_vector(z0, "r"))

        z1 = [pow(2, 3, poc.MOD)] + [(v * 2) % poc.MOD for v in z0[1:]]
        z2 = [pow(5, 3, poc.MOD)] + [(v * 5) % poc.MOD for v in z0[1:]]
        self.assertTrue(poc.check_ccs(struct, z1))
        self.assertTrue(poc.check_ccs(struct, z2))

        batch = [
            (poc.CCSInstance([z1[0]], poc.commit_vector(z1, "c1")), z1),
            (poc.CCSInstance([z2[0]], poc.commit_vector(z2, "c2")), z2),
        ]
        folded_inst, folded_z, metrics = poc.hypernova_multifold(struct, running, z0, batch)
        self.assertTrue(poc.check_lccs(struct, folded_inst, folded_z))
        self.assertEqual(metrics["cross_term_commitments"], 0)
        self.assertEqual(metrics["sumcheck_rounds"], 3)

    def test_soundness_rejects_corrupted_witness(self) -> None:
        struct, z0 = poc.make_ccs_from_degree(degree=2, num_rows=8, seed=99)
        r0 = poc.fiat_shamir_challenge(["snd-r0"], struct.s)
        v0 = [poc.mle_eval(poc.mat_vec_mul(M, z0), r0) for M in struct.matrices]
        running = poc.LCCSInstance(u=1, public_io=[z0[0]], r_x=r0, v=v0, commitment=poc.commit_vector(z0, "r"))
        bad_z = list(z0)
        bad_z[2] = (bad_z[2] + 7) % poc.MOD
        with self.assertRaises(ValueError):
            poc.hypernova_multifold(struct, running, z0, [(poc.CCSInstance([bad_z[0]], "bad"), bad_z)])


if __name__ == "__main__":
    unittest.main()
