"""Unit tests for HyperNova CCS & Multi-Folding PoC."""

from __future__ import annotations

import copy
import importlib.util
import sys
import unittest
from dataclasses import replace
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_hypernova_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestHyperNovaCCS(unittest.TestCase):
    @staticmethod
    def _setup(degree: int, rows: int, mu: int, seed: int = 42):  # type: ignore[no-untyped-def]
        struct, z0 = poc.make_ccs_from_degree(degree=degree, num_rows=rows, seed=seed)
        running = poc.make_lccs_instance(struct, z0, poc.fiat_shamir_challenge(["test-r0"], struct.s))
        witnesses = [poc.make_ccs_witness(struct, seed=seed + 10 + k) for k in range(mu)]
        return struct, running, z0, [(poc.make_ccs_instance(z), z) for z in witnesses]

    def test_degree_3_ccs_multifold_preserves_lccs_invariant(self) -> None:
        struct, running, z0, batch = self._setup(degree=3, rows=8, mu=2)
        for inst, z in batch:
            self.assertTrue(poc.check_ccs_instance(struct, inst, z))
        folded_inst, folded_z, metrics = poc.hypernova_multifold(struct, running, z0, batch)
        # Opens the homomorphically folded commitment, u and public input as well as every v_j
        self.assertTrue(poc.check_lccs(struct, folded_inst, folded_z))
        self.assertEqual(metrics["cross_term_commitments"], 0)
        self.assertEqual(metrics["sumcheck_rounds"], 3)

    def test_repeated_folding_keeps_the_invariant(self) -> None:
        struct, running, z, batch = self._setup(degree=2, rows=8, mu=4)
        for pair in batch:
            running, z, _ = poc.hypernova_multifold(struct, running, z, [pair])
            self.assertTrue(poc.check_lccs(struct, running, z))

    def test_lccs_check_covers_u_public_input_and_commitment(self) -> None:
        struct, running, z0, batch = self._setup(degree=2, rows=8, mu=1)
        inst, z, _ = poc.hypernova_multifold(struct, running, z0, batch)
        for changed in (
            replace(inst, u=(inst.u + 1) % poc.MOD),
            replace(inst, public_io=[(inst.public_io[0] + 1) % poc.MOD]),
            replace(inst, commitment=inst.commitment + 1),
            replace(inst, v=[(inst.v[0] + 1) % poc.MOD, *inst.v[1:]]),
        ):
            self.assertFalse(poc.check_lccs(struct, changed, z))

    def test_soundness_rejects_corrupted_witness(self) -> None:
        struct, running, z0, _ = self._setup(degree=2, rows=8, mu=0)
        bad_z = list(z0)
        bad_z[2] = (bad_z[2] + 7) % poc.MOD
        with self.assertRaises(ValueError):
            poc.hypernova_multifold(struct, running, z0, [(poc.make_ccs_instance(bad_z), bad_z)])

    def test_verifier_rejects_altered_proofs_and_statements(self) -> None:
        struct, running, z0, batch = self._setup(degree=2, rows=8, mu=2)
        insts = [inst for inst, _ in batch]
        proof, _ = poc.hypernova_prove_fold(struct, running, z0, batch)
        poc.hypernova_verify_fold(struct, running, insts, proof)
        for part in ("round_evals", "sigma", "thetas"):
            bad = copy.deepcopy(proof)
            rows = getattr(bad, part)
            target = rows if part == "sigma" else rows[-1]
            target[0] = (target[0] + 1) % poc.MOD
            with self.assertRaises(ValueError):
                poc.hypernova_verify_fold(struct, running, insts, bad)
        # The same proof does not carry over to another statement
        for changed in (replace(running, u=2), replace(running, commitment=running.commitment + 1)):
            with self.assertRaises(ValueError):
                poc.hypernova_verify_fold(struct, changed, insts, proof)

    def test_folding_challenge_depends_on_every_claimed_evaluation(self) -> None:
        struct, running, z0, batch = self._setup(degree=2, rows=8, mu=2)
        proof, _ = poc.hypernova_prove_fold(struct, running, z0, batch)
        other = copy.deepcopy(proof)
        other.thetas[1][2] = (other.thetas[1][2] + 1) % poc.MOD
        self.assertNotEqual(poc._fold_challenge(["t"], proof), poc._fold_challenge(["t"], other))


if __name__ == "__main__":
    unittest.main()
