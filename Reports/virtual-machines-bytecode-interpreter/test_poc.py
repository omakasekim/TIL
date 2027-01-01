"""Unit tests for Bytecode Compiler, Stack VM, and AST Tree-Walker."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("vm_bytecode_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestBytecodeVM(unittest.TestCase):
    def test_ast_and_vm_exact_equivalence(self) -> None:
        prog = poc.build_fib_mod_program(25)
        env = poc.run_ast(prog, {})
        code, slots = poc.BytecodeCompiler().compile(prog)
        locs, ops = poc.run_vm(code, len(slots))
        self.assertEqual(env["acc"], locs[slots["acc"]])
        # Sum of first 25 Fibonacci numbers F(0)..F(24) = F(26) - 1 = 121393 - 1 = 121392
        self.assertEqual(env["acc"], 121392)
        self.assertGreater(ops, 100)

    def test_vm_matches_ast_on_longer_loop(self) -> None:
        prog = poc.build_fib_mod_program(1000)
        code, slots = poc.BytecodeCompiler().compile(prog)
        locs, _ = poc.run_vm(code, len(slots))
        env = poc.run_ast(prog, {})
        self.assertEqual(locs[slots["acc"]], env["acc"])


if __name__ == "__main__":
    unittest.main()
