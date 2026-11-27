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

    def test_devirtualized_native_matches_obfuscated_vm(self) -> None:
        rng = random.Random(202)
        for _ in range(200):
            a, b = rng.getrandbits(32), rng.getrandbits(32)
            self.assertEqual(poc.run_obfuscated_vm(a, b), poc.run_devirtualized_native(a, b))


if __name__ == "__main__":
    unittest.main()
