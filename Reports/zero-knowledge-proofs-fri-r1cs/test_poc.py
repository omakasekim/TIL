"""Unit tests for PhD Module 02: Zero-Knowledge Proofs (R1CS, Schnorr, FRI)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_02_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestPhdZkProofs(unittest.TestCase):
    def test_r1cs_accepts_x3_rejects_x4(self) -> None:
        self.assertTrue(poc.verify_r1cs_cubic(3, 35)[0])
        self.assertFalse(poc.verify_r1cs_cubic(4, 35)[0])

    def test_fiat_shamir_schnorr_completeness_and_soundness(self) -> None:
        y, r, s = poc.schnorr_prove(777777, 123456)
        self.assertTrue(poc.schnorr_verify(y, r, s))
        self.assertFalse(poc.schnorr_verify(y, r, (s + 1) % poc.ZK_Q))

    def test_fri_accepts_low_degree_and_rejects_tampered(self) -> None:
        dom = poc.fri_domain(64)
        evals = poc.eval_poly([3, 1, 4, 1, 5, 9, 2, 6], dom)  # degree < 8
        self.assertTrue(poc.fri_commit_and_fold(evals, dom, target_deg=8)["final_constant"])
        tampered = list(evals)
        tampered[5] = (tampered[5] + 7) % poc.FRI_P
        self.assertFalse(poc.fri_commit_and_fold(tampered, dom, target_deg=8)["final_constant"])


if __name__ == "__main__":
    unittest.main()
