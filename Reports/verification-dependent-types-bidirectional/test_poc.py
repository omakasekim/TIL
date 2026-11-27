"""Unit tests for PhD-Y2: Bidirectional Dependent Type Checking with NbE."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("verif_deptypes_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestDependentTypes(unittest.TestCase):
    def test_polymorphic_identity_and_application(self) -> None:
        # id : Pi (A : Type). A -> A
        id_ty = poc.Pi("A", poc.UType(), poc.Pi("x", poc.Var("A"), poc.Var("A")))
        id_term = poc.Ann(poc.Lam("A", poc.Lam("x", poc.Var("x"))), id_ty)
        app = poc.App(poc.App(id_term, poc.Nat()), poc.nat_lit(3))
        chk = poc.DepTypeChecker()
        inferred = chk.infer({}, {}, 0, app)
        self.assertIsInstance(inferred, poc.VNat)

    def test_propositional_equality_via_nbe_reduction(self) -> None:
        add_fn = poc.build_nat_add_term()
        # Proof that add 2 3 == 5
        proof = poc.Ann(
            poc.Refl(poc.nat_lit(5)),
            poc.Eq(poc.Nat(), poc.App(poc.App(add_fn, poc.nat_lit(2)), poc.nat_lit(3)), poc.nat_lit(5)),
        )
        chk = poc.DepTypeChecker()
        ty = chk.infer({}, {}, 0, proof)
        self.assertIsInstance(ty, poc.VEq)

    def test_false_arithmetic_equality_rejected(self) -> None:
        add_fn = poc.build_nat_add_term()
        # False claim: add 2 2 == 5
        bad_proof = poc.Ann(
            poc.Refl(poc.nat_lit(5)),
            poc.Eq(poc.Nat(), poc.App(poc.App(add_fn, poc.nat_lit(2)), poc.nat_lit(2)), poc.nat_lit(5)),
        )
        chk = poc.DepTypeChecker()
        with self.assertRaises(poc.DepTypeError):
            chk.infer({}, {}, 0, bad_proof)


if __name__ == "__main__":
    unittest.main()
