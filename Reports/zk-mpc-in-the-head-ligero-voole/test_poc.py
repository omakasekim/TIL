"""Unit tests for MPC-in-the-Head, Ligero & VOLEitH PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd5_mpcit_h_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestMPCitHLigeroVOLE(unittest.TestCase):
    def test_mpcit_h_completeness_and_tamper_rejection(self) -> None:
        gates = poc.make_circuit(32, seed=10)
        proof = poc.prove_mpcit_h(gates, num_parties=8, seed=1)
        self.assertTrue(poc.verify_mpcit_h(proof, num_parties=8))
        # Tamper with one opened view
        some_party = next(iter(proof.opened_views))
        x, y, z = proof.opened_views[some_party][0]
        proof.opened_views[some_party][0] = ((x + 1) % poc.MOD, y, z)
        self.assertFalse(poc.verify_mpcit_h(proof, num_parties=8))

    def test_ligero_rs_completeness_and_soundness(self) -> None:
        gates = poc.make_circuit(24, seed=20)
        proof = poc.prove_ligero(gates, num_cols=24, num_queries=6)
        num_rows = (24 * 3 + 7) // 8
        self.assertTrue(poc.verify_ligero(proof, num_rows=num_rows))
        proof.combined_row[0] = (proof.combined_row[0] + 1) % poc.MOD
        self.assertFalse(poc.verify_ligero(proof, num_rows=num_rows))

    def test_voleith_soundness_rejects_unsatisfied_gate(self) -> None:
        gates = poc.make_circuit(64, seed=30)
        self.assertTrue(poc.verify_voleith(poc.prove_voleith(gates, seed=5)))
        gates[17] = poc.MulGate(gates[17].x, gates[17].y, (gates[17].z + 7) % poc.MOD)
        self.assertFalse(poc.verify_voleith(poc.prove_voleith(gates, seed=5)))


if __name__ == "__main__":
    unittest.main()
