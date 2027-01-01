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

    def test_step_type_does_not_capture_motive_variables(self) -> None:
        # P(o, m) is Nat, except P(1, 0) = Nat and P(1, m) = Empty for m > 0. For fixed o = 1
        # the step P(1, 0) -> P(1, 1) is false, but P(k, k) -> P(k, k + 1) holds for every k.
        # If the step type binds the motive's own variable k, the term below proves Empty.
        nat, u, zero, var, lam, suc, elim = poc.Nat(), poc.UType(), poc.Zero(), poc.Var, poc.Lam, poc.Succ, poc.NatElim
        empty = poc.Pi("A", u, var("A"))
        same = lam("x", var("x"))

        def fam(o: poc.Term, m: poc.Term) -> poc.Term:
            only_zero = elim(lam("_", u), nat, lam("_", lam("_", empty)), m)
            at_succ = elim(lam("_", u), only_zero, lam("_", lam("_", nat)), var("j"))
            return elim(lam("_", u), nat, lam("j", lam("_", at_succ)), o)

        def arrow(o: poc.Term) -> poc.Term:
            return poc.Pi("h", fam(o, o), fam(o, suc(o)))

        base = elim(
            lam("o", fam(var("o"), zero)),
            zero,
            lam("i", lam("_", elim(lam("o", fam(suc(var("o")), zero)), zero, lam("_", lam("_", zero)), var("i")))),
            var("k"),
        )
        diagonal_step = lam(
            "s",
            elim(
                lam("o", arrow(var("o"))),
                same,
                lam("i", lam("_", elim(lam("o", arrow(suc(var("o")))), same, lam("_", lam("_", same)), var("i")))),
                var("s"),
            ),
        )
        one = suc(zero)
        proof = poc.Ann(
            lam("k", elim(lam("m", fam(var("k"), var("m"))), base, diagonal_step, one)),
            poc.Pi("k", nat, fam(var("k"), one)),
        )
        with self.assertRaises(poc.DepTypeError):
            poc.DepTypeChecker().infer({}, {}, 0, poc.Ann(poc.App(proof, one), empty))

    def test_functions_are_equal_up_to_eta(self) -> None:
        nat, var, lam, app = poc.Nat(), poc.Var, poc.Lam, poc.App
        fn_ty = poc.Pi("n", nat, nat)
        eta = poc.Ann(
            lam("f", poc.Refl(var("f"))),
            poc.Pi("f", fn_ty, poc.Eq(fn_ty, var("f"), lam("x", app(var("f"), var("x"))))),
        )
        self.assertIsInstance(poc.DepTypeChecker().infer({}, {}, 0, eta), poc.VPi)
        # The argument must not occur in the function part: y -> f y y is not f x
        two = poc.Pi("a", nat, fn_ty)
        diag = poc.Ann(
            lam("f", poc.Refl(var("f"))),
            poc.Pi("f", two, poc.Eq(two, var("f"), lam("x", lam("y", app(app(var("f"), var("y")), var("y")))))),
        )
        with self.assertRaises(poc.DepTypeError):
            poc.DepTypeChecker().infer({}, {}, 0, diag)


if __name__ == "__main__":
    unittest.main()
