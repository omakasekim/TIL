"""Unit tests for Information Flow Control (Volpano-Smith & Noninterference)."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_ifc_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestInformationFlow(unittest.TestCase):
    def test_volpano_smith_is_sound_zero_false_negatives(self) -> None:
        for name, prog, labels in poc.build_benchmark_suite():
            if poc.check_volpano_smith(prog, labels, track_pc=True):
                self.assertTrue(
                    poc.is_semantically_noninterfering(prog, labels),
                    f"VSI unsoundly accepted leaky program: {name}",
                )

    def test_explicit_taint_misses_implicit_branch_leak(self) -> None:
        suite = dict((name, (prog, labels)) for name, prog, labels in poc.build_benchmark_suite())
        prog, labels = suite["implicit_branch"]
        self.assertFalse(poc.is_semantically_noninterfering(prog, labels))
        self.assertTrue(poc.check_volpano_smith(prog, labels, track_pc=False))
        self.assertFalse(poc.check_volpano_smith(prog, labels, track_pc=True))

    def test_a_run_that_does_not_finish_has_no_output(self) -> None:
        # h > 0 loops for ever, so the only finished runs have h = 0 and there is nothing to compare
        labels = {"l": poc.LOW, "h": poc.HIGH}
        for body in ([], [poc.Assign("h", poc.Const(1))]):
            prog = [poc.WhileStmt(poc.BinOp(">", poc.Var("h"), poc.Const(0)), body), poc.Assign("l", poc.Const(1))]
            self.assertIsNone(poc.exec_stmts(prog, {"l": 0, "h": 1}))
            self.assertEqual(poc.exec_stmts(prog, {"l": 0, "h": 0}), {"l": 1, "h": 0})
            self.assertTrue(poc.check_volpano_smith(prog, labels))
            self.assertTrue(poc.is_semantically_noninterfering(prog, labels))

    def test_every_accepted_random_program_is_noninterfering(self) -> None:
        rng = random.Random(11)
        labels = {"l": poc.LOW, "l2": poc.LOW, "h": poc.HIGH, "h2": poc.HIGH}

        def expr(depth: int):
            if depth == 0 or rng.random() < 0.4:
                return poc.Var(rng.choice(list(labels))) if rng.random() < 0.7 else poc.Const(rng.randrange(3))
            return poc.BinOp(rng.choice(["+", "-", "==", ">", "<"]), expr(depth - 1), expr(depth - 1))

        def block(depth: int):
            out = []
            for _ in range(rng.randrange(1, 4)):
                roll = rng.random()
                if depth == 0 or roll < 0.6:
                    out.append(poc.Assign(rng.choice(list(labels)), expr(1)))
                elif roll < 0.85:
                    out.append(poc.IfStmt(expr(1), block(depth - 1), block(depth - 1)))
                else:
                    out.append(poc.WhileStmt(expr(1), block(depth - 1)))
            return out

        accepted = 0
        for _ in range(1500):
            prog = block(2)
            if poc.check_volpano_smith(prog, labels):
                accepted += 1
                self.assertTrue(poc.is_semantically_noninterfering(prog, labels), prog)
        self.assertGreater(accepted, 200)


if __name__ == "__main__":
    unittest.main()
