"""Unit tests for Binary Devirtualization & SiMBA MBA Deobfuscation."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("verif_mba_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestMbaDevirtualization(unittest.TestCase):
    def test_simba_recovers_all_mba_identities(self) -> None:
        rng = random.Random(101)
        for bm in poc.BENCHMARKS:
            simp = poc.simba_deobfuscate(bm.obf_fn, bm.num_vars)
            equiv, _ = poc.verify_bitvector_equivalence(bm.obf_fn, simp, bm.num_vars, rng)
            self.assertTrue(equiv, f"Equivalence failed for {bm.name}")
            self.assertLess(simp.ast_nodes, bm.obf_ast_nodes)

    def test_recovered_text_is_the_canonical_form_and_node_counts_are_real(self) -> None:
        # Counted by hand: every operator and every operand is one node.
        counts = {"mba_add": (27, 3), "mba_sub": (10, 3), "mba_xor": (15, 3), "mba_affine": (29, 9), "mba_3var": (26, 5)}
        for bm in poc.BENCHMARKS:
            simp = poc.simba_deobfuscate(bm.obf_fn, bm.num_vars)
            self.assertEqual(simp.pretty, bm.expected_canonical)
            self.assertEqual((bm.obf_ast_nodes, simp.ast_nodes), counts[bm.name])

    def test_printed_expression_evaluates_to_the_function(self) -> None:
        rng = random.Random(7)
        mask = 0xFFFFFFFF
        bitwise = [
            lambda x, y, z: x, lambda x, y, z: y, lambda x, y, z: z, lambda x, y, z: x | y,
            lambda x, y, z: x & ~z, lambda x, y, z: x ^ y ^ z, lambda x, y, z: ~(y | z), lambda x, y, z: x & y & z,
        ]
        for _ in range(60):
            coeffs = [rng.randint(-4, 4) for _ in bitwise]
            const = rng.randint(-9, 9)

            def fn(v: tuple[int, ...]) -> int:
                return (const + sum(c * f(*v) for c, f in zip(coeffs, bitwise))) & mask

            text = poc.simba_deobfuscate(fn, 3).pretty
            for _ in range(10):
                v = tuple(rng.getrandbits(32) for _ in range(3))
                self.assertEqual(eval(text, {}, dict(zip("xyz", v))) & mask, fn(v), text)

    def test_devirtualizer_lifts_other_programs(self) -> None:
        self.assertEqual(poc.devirtualize(poc.PROGRAM), "((x + y) ^ (x - y))")
        rng = random.Random(8)
        for _ in range(30):
            program, depth = [], 0
            while depth != 1 or len(program) < 9:
                if depth < 2 or (len(program) < 9 and rng.random() < 0.5):
                    program.append(("PUSH", rng.choice("xy")))
                    depth += 1
                else:
                    program.append((rng.choice(["MBA_ADD", "MBA_SUB", "MBA_XOR"]), ""))
                    depth -= 1
            lifted = poc.compile_mba(poc.devirtualize(program + [("HALT", "")]), 2)
            for _ in range(5):
                a, b = rng.getrandbits(32), rng.getrandbits(32)
                self.assertEqual(lifted((a, b)), poc.run_obfuscated_vm(a, b, program))

    def test_devirtualized_native_matches_obfuscated_vm(self) -> None:
        rng = random.Random(202)
        for _ in range(200):
            a, b = rng.getrandbits(32), rng.getrandbits(32)
            self.assertEqual(poc.run_obfuscated_vm(a, b), poc.run_devirtualized_native(a, b))


if __name__ == "__main__":
    unittest.main()
