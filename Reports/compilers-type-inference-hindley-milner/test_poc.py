"""Unit tests for Masters-Y1 Module 09: Hindley-Milner Type Inference (Algorithm W)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("m09_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestHindleyMilner(unittest.TestCase):
    def test_let_polymorphism_instantiates_id_at_two_types(self) -> None:
        # let id = \x. x in (id 42, id True)  :  (Int, Bool)
        expr = poc.Let(
            "id",
            poc.Abs("x", poc.Var("x")),
            poc.Pair(
                poc.App(poc.Var("id"), poc.IntLit(42)),
                poc.App(poc.Var("id"), poc.BoolLit(True)),
            ),
        )
        inf = poc.Inferencer()
        _, ty = inf.infer({}, expr)
        self.assertEqual(poc.format_type(ty), "(Int, Bool)")

    def test_occurs_check_rejects_self_application(self) -> None:
        # \x. x x  -> infinite type t1 = t1 -> t2
        omega_half = poc.Abs("x", poc.App(poc.Var("x"), poc.Var("x")))
        inf = poc.Inferencer()
        with self.assertRaises(poc.TypeErrorHM):
            inf.infer({}, omega_half)

    def test_compose_principal_type(self) -> None:
        # \f. \g. \x. f (g x)
        compose = poc.Abs("f", poc.Abs("g", poc.Abs("x", poc.App(poc.Var("f"), poc.App(poc.Var("g"), poc.Var("x"))))))
        inf = poc.Inferencer()
        _, ty = inf.infer({}, compose)
        self.assertIsInstance(ty, poc.TFun)
        self.assertIsInstance(ty.arg, poc.TFun)

    def test_if_branch_mismatch_raises(self) -> None:
        bad_if = poc.If(poc.BoolLit(True), poc.IntLit(1), poc.BoolLit(False))
        inf = poc.Inferencer()
        with self.assertRaises(poc.TypeErrorHM):
            inf.infer({}, bad_if)


if __name__ == "__main__":
    unittest.main()
