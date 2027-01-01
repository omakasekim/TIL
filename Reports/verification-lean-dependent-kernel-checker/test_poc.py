"""Unit tests for Minimal Dependent Type Theory Kernel Checker."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("verif_lean_kernel_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestDependentKernel(unittest.TestCase):
    def test_standard_theorems_typecheck(self) -> None:
        kernel, rows = poc.build_standard_theorems()
        self.assertGreaterEqual(len(rows), 7)
        self.assertTrue(all(r["verified"] for r in rows))
        self.assertIn("eq_symm", kernel.defs)
        self.assertIn("eq_trans", kernel.defs)

    def test_unsound_proofs_rejected(self) -> None:
        kernel, _ = poc.build_standard_theorems()
        # False arithmetic equality
        with self.assertRaises(poc.TypeErrorKernel):
            kernel.define(
                "false_arith",
                poc.EqT(poc.NatT(), poc.App(poc.App(poc.Var("nat_add"), poc.nat_lit(2)), poc.nat_lit(2)), poc.nat_lit(5)),
                poc.Refl(poc.NatT(), poc.nat_lit(5)),
            )
        # Ill-typed application (applying Nat to Nat)
        with self.assertRaises(poc.TypeErrorKernel):
            kernel.infer(poc.App(poc.Zero(), poc.Zero()), {})

    def test_shadowed_binder_does_not_prove_every_proposition(self) -> None:
        # fun (A : Type) (a : A) (A : Type) => a has type Pi A. A -> Pi A'. A. If the inner A is
        # confused with the outer one, it proves Pi A. A -> Pi B. B: every type is inhabited.
        sort1, var = poc.Sort(1), poc.Var
        term = poc.Lam("A", sort1, poc.Lam("a", var("A"), poc.Lam("A", sort1, var("a"))))
        explosion = poc.Pi("A", sort1, poc.Pi("a", var("A"), poc.Pi("B", sort1, var("B"))))
        honest = poc.Pi("A", sort1, poc.Pi("a", var("A"), poc.Pi("B", sort1, var("A"))))
        with self.assertRaises(poc.TypeErrorKernel):
            poc.Kernel().define("explosion", explosion, term)
        poc.Kernel().define("honest", honest, term)

    def test_bound_variable_is_not_unfolded_as_a_definition(self) -> None:
        # After `x := 0`, a binder called x must stay a variable: Pi x. x = 0 is false.
        nat, zero, var = poc.NatT(), poc.Zero(), poc.Var
        kernel = poc.Kernel()
        kernel.define("x", nat, zero)
        x_is_zero = poc.EqT(nat, var("x"), zero)
        proof = poc.Lam("x", nat, poc.App(poc.Lam("h", x_is_zero, var("h")), poc.Refl(nat, zero)))
        with self.assertRaises(poc.TypeErrorKernel):
            kernel.define("all_zero", poc.Pi("m", nat, poc.EqT(nat, var("m"), zero)), proof)

    def test_recursor_step_type_does_not_capture_motive_variables(self) -> None:
        # Same term with the outer variable called n or k: both are valid proofs of k = k.
        nat, var = poc.NatT(), poc.Var
        for name in ("n", "ih", "k"):
            motive = poc.Lam("m", nat, poc.Pi("h", poc.EqT(nat, var(name), var("m")), poc.EqT(nat, var(name), var("m"))))
            term = poc.Lam(
                name,
                nat,
                poc.NatRec(
                    motive,
                    poc.Lam("h", poc.EqT(nat, var(name), poc.Zero()), var("h")),
                    poc.Lam(
                        "j",
                        nat,
                        poc.Lam("r", poc.App(motive, var("j")), poc.Lam("h", poc.EqT(nat, var(name), poc.Succ(var("j"))), var("h"))),
                    ),
                    poc.Succ(poc.Zero()),
                ),
            )
            self.assertIsInstance(poc.Kernel().infer(term, {}), poc.Pi)

    def test_recursor_motives_must_be_families_of_types(self) -> None:
        nat, zero, var = poc.NatT(), poc.Zero(), poc.Var
        # The motive Nat applied to an index is ill-typed: (Nat n) is not a type at all
        unbound = poc.Lam("z", nat, poc.App(poc.Lam("_", poc.Sort(1), nat), var("no_such_variable")))
        with self.assertRaises(poc.TypeErrorKernel):
            poc.Kernel().infer(poc.EqRec(nat, zero, unbound, zero, zero, poc.Refl(nat, zero)), {})

    def test_definitions_cannot_be_replaced(self) -> None:
        # Otherwise a proof of x = 0 would turn into a proof of 1 = 0 once x is redefined.
        nat, zero = poc.NatT(), poc.Zero()
        kernel = poc.Kernel()
        kernel.define("x", nat, zero)
        kernel.define("x_is_zero", poc.EqT(nat, poc.Var("x"), zero), poc.Refl(nat, zero))
        with self.assertRaises(poc.TypeErrorKernel):
            kernel.define("x", nat, poc.Succ(zero))


if __name__ == "__main__":
    unittest.main()
