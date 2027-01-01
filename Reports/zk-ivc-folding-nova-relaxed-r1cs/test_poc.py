"""Unit tests for PhD-Y2: Nova-Style IVC & Relaxed R1CS Folding Scheme."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("zk_nova_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestNovaFolding(unittest.TestCase):
    def test_pedersen_additive_homomorphism(self) -> None:
        ck = poc.PedersenCommitment(max_len=8)
        v1 = [3, 17, 42, 99]
        v2 = [5, 11, 23, 7]
        r = 12345
        combined = [(a + r * b) % poc.P for a, b in zip(v1, v2)]
        self.assertEqual(
            ck.commit(combined),
            ck.fold_commitments(ck.commit(v1), ck.commit(v2), r),
        )

    def test_single_fold_satisfies_relaxed_r1cs_and_matches_verifier(self) -> None:
        r1cs = poc.build_cubic_step_r1cs(rounds=3)
        ck = poc.PedersenCommitment(max_len=max(r1cs.num_constraints, r1cs.num_vars))
        i1, w1, s1 = poc.generate_step_instance(r1cs, ck, 7, rounds=3)
        i2, w2, _ = poc.generate_step_instance(r1cs, ck, s1, rounds=3)

        self.assertTrue(poc.is_satisfied_relaxed(r1cs, ck, i1, w1))
        self.assertTrue(poc.is_satisfied_relaxed(r1cs, ck, i2, w2))

        folded_i, folded_w, comm_T, _ = poc.fold_prover(r1cs, ck, i1, w1, i2, w2)
        ver_i = poc.fold_verifier(ck, i1, i2, comm_T)

        self.assertEqual(folded_i, ver_i)
        self.assertTrue(poc.is_satisfied_relaxed(r1cs, ck, folded_i, folded_w))
        # Folded slack E should be non-trivial (not all zeros)
        self.assertTrue(any(e != 0 for e in folded_w.E))

    def test_tampered_witness_rejected_after_folding(self) -> None:
        r1cs = poc.build_cubic_step_r1cs(rounds=2)
        ck = poc.PedersenCommitment(max_len=max(r1cs.num_constraints, r1cs.num_vars))
        i1, w1, s1 = poc.generate_step_instance(r1cs, ck, 10, rounds=2)
        i2, w2, _ = poc.generate_step_instance(r1cs, ck, s1, rounds=2)
        folded_i, folded_w, _, _ = poc.fold_prover(r1cs, ck, i1, w1, i2, w2)

        bad_w_list = list(folded_w.W)
        bad_w_list[0] = (bad_w_list[0] + 1) % poc.P
        bad_wit = poc.RelaxedR1CSWitness(W=tuple(bad_w_list), E=folded_w.E)
        self.assertFalse(poc.is_satisfied_relaxed(r1cs, ck, folded_i, bad_wit))

    def test_step_must_be_fresh_and_continue_the_chain(self) -> None:
        r1cs = poc.build_cubic_step_r1cs(rounds=2)
        ck = poc.PedersenCommitment(max_len=max(r1cs.num_constraints, r1cs.num_vars))
        i1, w1, s1 = poc.generate_step_instance(r1cs, ck, 10, rounds=2)
        i2, w2, _ = poc.generate_step_instance(r1cs, ck, s1, rounds=2)
        skipped, w_skipped, _ = poc.generate_step_instance(r1cs, ck, s1 + 1, rounds=2)
        # Folding alone accepts a step that does not start at the previous output
        folded_i, folded_w, _, _ = poc.fold_prover(r1cs, ck, i1, w1, skipped, w_skipped)
        self.assertTrue(poc.is_satisfied_relaxed(r1cs, ck, folded_i, folded_w))
        self.assertTrue(poc.check_step_instance(ck, s1, i2))
        self.assertFalse(poc.check_step_instance(ck, s1, skipped))
        # A relaxed instance with the right states is no proof of a single step either
        relaxed, _, _, _ = poc.fold_prover(r1cs, ck, i1, w1, i2, w2)
        posed = poc.RelaxedR1CSInstance(relaxed.comm_W, relaxed.comm_E, relaxed.u, i2.X)
        self.assertFalse(poc.check_step_instance(ck, s1, posed))

    def test_multi_step_ivc_chain(self) -> None:
        res = poc.run_ivc_chain(steps=12, rounds_per_step=4, seed_input=99)
        self.assertTrue(res["satisfied"])
        self.assertEqual(res["nova_final_constraints"], res["constraints_per_step"])
        self.assertEqual(res["naive_total_constraints"], 12 * res["constraints_per_step"])


if __name__ == "__main__":
    unittest.main()
