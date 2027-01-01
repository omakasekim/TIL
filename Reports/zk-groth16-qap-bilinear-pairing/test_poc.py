"""Unit tests for Groth16 zk-SNARK (R1CS -> QAP -> Bilinear Pairing)."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("zk_groth16_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestGroth16(unittest.TestCase):
    def test_tate_pairing_bilinearity_and_nondegeneracy(self) -> None:
        e_base = poc.tate_pairing(poc.G1, poc.G2)
        self.assertNotEqual(e_base, poc.Fp2(1, 0))
        a, b = 17, 29
        lhs = poc.tate_pairing(poc.ec_mul(a, poc.G1), poc.ec_mul(b, poc.G2))
        rhs = e_base ** (a * b)
        self.assertEqual(lhs, rhs)

    def test_groth16_completeness_zero_knowledge_and_soundness(self) -> None:
        rng = random.Random(42)
        r1cs, witness = poc.build_cubic_chain_r1cs(6, x_val=5)
        qap = poc.r1cs_to_qap(r1cs)
        pk, vk = poc.groth16_setup(qap, rng)
        pub = witness[: qap.num_public]

        p1 = poc.groth16_prove(qap, pk, witness, rng)
        p2 = poc.groth16_prove(qap, pk, witness, rng)
        # Randomized blinding produces distinct proofs that both verify
        self.assertNotEqual(p1.A, p2.A)
        self.assertTrue(poc.groth16_verify(vk, pub, p1))
        self.assertTrue(poc.groth16_verify(vk, pub, p2))

        # Tampering with public input or proof fails verification
        self.assertFalse(poc.groth16_verify(vk, [pub[0], (pub[1] + 7) % poc.R_ORDER], p1))
        forged = poc.Groth16Proof(poc.ec_add(p1.A, poc.G1), p1.B, p1.C)
        self.assertFalse(poc.groth16_verify(vk, pub, forged))

    def test_invalid_witness_rejected_by_qap_divisibility(self) -> None:
        rng = random.Random(7)
        r1cs, witness = poc.build_cubic_chain_r1cs(4, x_val=3)
        qap = poc.r1cs_to_qap(r1cs)
        pk, _ = poc.groth16_setup(qap, rng)
        bad_witness = list(witness)
        bad_witness[1] = (bad_witness[1] + 1) % poc.R_ORDER
        with self.assertRaises(ValueError):
            poc.groth16_prove(qap, pk, bad_witness, rng)

    def test_one_proof_verifies_for_exactly_one_statement(self) -> None:
        rng = random.Random(3)
        r1cs, witness = poc.build_cubic_chain_r1cs(4, x_val=3)
        qap = poc.r1cs_to_qap(r1cs)
        pk, vk = poc.groth16_setup(qap, rng)
        proof = poc.groth16_prove(qap, pk, witness, rng)
        one, out = witness[:2]
        self.assertTrue(poc.groth16_verify(vk, [one, out], proof))
        self.assertFalse(poc.groth16_verify(vk, [one, out + poc.R_ORDER], proof))
        # Some output matches a changed constant wire; the verifier must insist on 1
        accepted = [y for y in range(poc.R_ORDER) if poc.groth16_verify(vk, [2, y], proof)]
        self.assertEqual(accepted, [])


if __name__ == "__main__":
    unittest.main()
