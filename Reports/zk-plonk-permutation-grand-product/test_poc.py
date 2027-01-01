"""Unit tests for PhD-Y2: PLONK Arithmetization & Permutation Grand-Product."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("zk_plonk_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestPlonkPermutation(unittest.TestCase):
    def test_valid_fibonacci_circuit_passes(self) -> None:
        circuit, wit = poc.build_fibonacci_circuit(16)
        proof = poc.plonk_prove(circuit, wit)
        self.assertEqual(proof.gate_violations, 0)
        self.assertEqual(proof.z_wrap, 1)
        self.assertTrue(poc.plonk_verify(circuit, wit, proof))

    def test_broken_copy_constraint_fails_even_with_valid_gates(self) -> None:
        circuit, wit = poc.build_fibonacci_circuit(8)
        # Modify row 3 so a[3] + b[3] == c[3] still holds locally,
        # but breaks wire continuity c[1] == a[3]!
        wit.a[3] = (wit.a[3] + 10) % poc.P
        wit.c[3] = (wit.a[3] + wit.b[3]) % poc.P
        # Also keep row 4 locally valid? Even if row 4 fails, check grand-product directly:
        wit.b[4] = wit.c[3]
        wit.c[4] = (wit.a[4] + wit.b[4]) % poc.P
        # Restore local gate validity for rows 5..7 without respecting row 3's input wire
        for i in range(5, 8):
            wit.a[i] = wit.b[i - 1]
            wit.b[i] = wit.c[i - 1]
            wit.c[i] = (wit.a[i] + wit.b[i]) % poc.P

        proof = poc.plonk_prove(circuit, wit)
        self.assertEqual(proof.gate_violations, 0)  # All gates locally satisfied!
        self.assertNotEqual(proof.z_wrap, 1)  # Permutation grand product catches broken copy!
        self.assertFalse(poc.plonk_verify(circuit, wit, proof))

    def test_wire_cosets_are_disjoint_for_every_domain_size(self) -> None:
        # k*H = H for the domain of size n exactly when k^n = 1; 2^20 is the largest domain
        for shift in (poc.K1, poc.K2, poc.K2 * poc.inv_mod(poc.K1)):
            self.assertNotEqual(pow(shift, 1 << 20, poc.P), 1)

    def test_gate_violation_rejected(self) -> None:
        circuit, wit = poc.build_fibonacci_circuit(8)
        wit.c[7] = (wit.c[7] + 1) % poc.P
        proof = poc.plonk_prove(circuit, wit)
        self.assertEqual(proof.gate_violations, 1)
        self.assertFalse(poc.plonk_verify(circuit, wit, proof))


if __name__ == "__main__":
    unittest.main()
