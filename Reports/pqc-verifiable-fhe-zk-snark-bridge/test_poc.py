"""Unit tests for Verifiable FHE (vFHE) ZK-SNARK Bridge PoC."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd5_vfhe_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestVerifiableFHEBridge(unittest.TestCase):
    def test_valid_rlwe_encryption_verifies(self) -> None:
        rng = random.Random(101)
        d = 32
        a = [rng.randrange(poc.MOD_Q) for _ in range(d)]
        s = [rng.choice((-1, 0, 1)) for _ in range(d)]
        e = [rng.randint(-4, 4) for _ in range(d)]
        m = [rng.randrange(poc.PLAIN_T) for _ in range(d)]
        c1, proof = poc.prove_vfhe_encryption(a, s, e, m)
        self.assertTrue(poc.verify_vfhe_proof(proof, a, c1))

    def test_excessive_noise_or_tampered_ciphertext_rejected(self) -> None:
        rng = random.Random(202)
        d = 16
        a = [rng.randrange(poc.MOD_Q) for _ in range(d)]
        s = [rng.choice((-1, 0, 1)) for _ in range(d)]
        e_bad = [12] + [0] * (d - 1)  # exceeds err_bound=4
        m = [1] * d
        c1_bad, proof_bad = poc.prove_vfhe_encryption(a, s, e_bad, m)
        self.assertFalse(poc.verify_vfhe_proof(proof_bad, a, c1_bad))

        e_ok = [1] * d
        c1, proof = poc.prove_vfhe_encryption(a, s, e_ok, m)
        c1_tampered = list(c1)
        c1_tampered[2] = (c1_tampered[2] + 5) % poc.MOD_Q
        self.assertFalse(poc.verify_vfhe_proof(proof, a, c1_tampered))

    def test_forged_evaluations_for_a_garbage_ciphertext_rejected(self) -> None:
        rng = random.Random(303)
        d = 16
        a = [rng.randrange(poc.MOD_Q) for _ in range(d)]
        zero = [0] * d
        _, proof = poc.prove_vfhe_encryption(a, zero, zero, zero)
        garbage = [rng.randrange(poc.MOD_Q) for _ in range(d)]
        # Recommit to the garbage and solve the scalar identity for the unopened value r(alpha)
        proof.commits["c1"] = poc.commit_poly("c1", garbage)
        tag = "vfhe:" + ":".join(f"{k}={v}" for k, v in sorted(proof.commits.items()))
        proof.alpha = poc.fs_challenge_p(tag)
        p = poc.SNARK_P
        proof.evals = dict.fromkeys(proof.evals, 0)
        proof.evals["a"] = poc.eval_horner_mod_p(a, proof.alpha)
        proof.evals["c1"] = poc.eval_horner_mod_p(garbage, proof.alpha)
        proof.evals["r"] = -proof.evals["c1"] * pow(poc.MOD_Q, -1, p) % p
        self.assertFalse(poc.verify_vfhe_proof(proof, a, garbage))

    def test_affine_evaluation_proof(self) -> None:
        rng = random.Random(404)
        d = 16
        a = [rng.randrange(poc.MOD_Q) for _ in range(d)]
        s = [rng.choice((-1, 0, 1)) for _ in range(d)]
        m = [rng.randrange(poc.PLAIN_T) for _ in range(d)]
        c1, _ = poc.prove_vfhe_encryption(a, s, [rng.randint(-4, 4) for _ in range(d)], m)
        w = [0, 1] + [0] * (d - 2)  # multiplication by X rotates m and flips the wrapped sign
        bias = [3] * d
        ct_out, proof = poc.prove_affine_evaluation((a, c1), w, bias)
        self.assertTrue(poc.verify_affine_evaluation(proof, (a, c1), ct_out))
        expected = [(x + 3) % poc.PLAIN_T for x in [-m[-1], *m[:-1]]]
        self.assertEqual(poc.decrypt(ct_out, s), expected)

        other, other_proof = poc.prove_affine_evaluation((a, c1), [1] + [0] * (d - 1), bias)
        mixed = poc.AffineProof(mask=proof.mask, body=other_proof.body)  # two different weights
        self.assertFalse(poc.verify_affine_evaluation(mixed, (a, c1), (ct_out[0], other[1])))
        self.assertFalse(poc.verify_affine_evaluation(proof, (a, c1), other))


if __name__ == "__main__":
    unittest.main()
