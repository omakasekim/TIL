"""Unit tests for MPC-in-the-Head, Ligero & VOLEitH PoC."""

from __future__ import annotations

import copy
import importlib.util
import sys
import unittest
from dataclasses import fields
from pathlib import Path
from typing import Callable

_SPEC = importlib.util.spec_from_file_location("phd5_mpcit_h_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestMPCitHLigeroVOLE(unittest.TestCase):
    def _assert_alterations_rejected(self, proof: object, verify: Callable[[object], bool]) -> None:
        """Every single change to a field of the proof must be refused."""
        for field in fields(proof):  # type: ignore[arg-type]
            bad = copy.deepcopy(proof)
            value = getattr(bad, field.name)
            if isinstance(value, bytes):
                setattr(bad, field.name, bytes([value[0] ^ 1]) + value[1:])
            elif isinstance(value, int):
                setattr(bad, field.name, (value + 1) % poc.MOD)
            elif isinstance(value[0], bytes):
                value[0] = bytes([value[0][0] ^ 1]) + value[0][1:]
            elif isinstance(value[0], tuple):
                value[0] = ((value[0][0] + 1) % poc.MOD, *value[0][1:])
            elif isinstance(value[0], list) and isinstance(value[0][0], bytes):
                value[0][0] = bytes([value[0][0][0] ^ 1]) + value[0][0][1:]
            elif isinstance(value[0], list):
                value[0][0] = (value[0][0] + 1) % poc.MOD
            else:
                value[0] = (value[0] + 1) % poc.MOD
            self.assertFalse(verify(bad), field.name)

    def test_mpcit_h_completeness_and_tamper_rejection(self) -> None:
        gates = poc.make_circuit(12, seed=10)
        outputs = poc.public_outputs(gates)
        for parties in (2, 8, 16):
            proof = poc.prove_mpcit_h(gates, num_parties=parties, seed=1)
            self.assertTrue(poc.verify_mpcit_h(proof, outputs, num_parties=parties))
        self._assert_alterations_rejected(proof, lambda p: poc.verify_mpcit_h(p, outputs, num_parties=16))

    def test_ligero_rs_completeness_and_soundness(self) -> None:
        gates = poc.make_circuit(21, seed=20)
        outputs = poc.public_outputs(gates)
        proof = poc.prove_ligero(gates)
        self.assertTrue(poc.verify_ligero(proof, outputs))
        self._assert_alterations_rejected(proof, lambda p: poc.verify_ligero(p, outputs))

    def test_voleith_completeness_and_tamper_rejection(self) -> None:
        gates = poc.make_circuit(40, seed=30)
        outputs = poc.public_outputs(gates)
        for seed in range(20):  # covers most values of Delta
            proof = poc.prove_voleith(gates, seed=seed)
            self.assertTrue(poc.verify_voleith(proof, outputs))
        self._assert_alterations_rejected(proof, lambda p: poc.verify_voleith(p, outputs))

    def test_every_proof_system_rejects_an_unsatisfied_gate(self) -> None:
        gates = poc.make_circuit(20, seed=31)
        gates[17] = poc.MulGate(gates[17].x, gates[17].y, (gates[17].z + 7) % poc.MOD)
        outputs = poc.public_outputs(gates)
        self.assertFalse(poc.verify_mpcit_h(poc.prove_mpcit_h(gates, 16), outputs, 16))
        self.assertFalse(poc.verify_ligero(poc.prove_ligero(gates), outputs))
        self.assertFalse(poc.verify_voleith(poc.prove_voleith(gates), outputs))

    def test_proof_holds_for_its_statement_only(self) -> None:
        gates = poc.make_circuit(9, seed=32)
        other = poc.public_outputs(gates)
        other[3] = (other[3] + 1) % poc.MOD
        self.assertFalse(poc.verify_mpcit_h(poc.prove_mpcit_h(gates, 8), other, 8))
        self.assertFalse(poc.verify_ligero(poc.prove_ligero(gates), other))
        self.assertFalse(poc.verify_voleith(poc.prove_voleith(gates), other))

    def test_seed_tree_reveals_all_leaves_but_one(self) -> None:
        root = bytes(range(16))
        leaves = poc.seed_tree_leaves(root, 16)
        self.assertEqual(len(set(leaves)), 16)
        for hidden in range(16):
            siblings = poc.seed_tree_open(root, 16, hidden)
            self.assertEqual(len(siblings), 4)
            expected = [None if i == hidden else leaf for i, leaf in enumerate(leaves)]
            self.assertEqual(poc.seed_tree_rebuild(siblings, 16, hidden), expected)


if __name__ == "__main__":
    unittest.main()
