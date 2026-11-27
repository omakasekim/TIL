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


if __name__ == "__main__":
    unittest.main()
