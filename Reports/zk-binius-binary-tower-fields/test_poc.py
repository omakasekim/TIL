"""Unit tests for Binius Binary Tower Fields PoC."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd5_binius_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestBiniusTowerFields(unittest.TestCase):
    def test_tower_field_axioms_and_inversion(self) -> None:
        rng = random.Random(7)
        for level in (1, 2, 3, 4):
            max_val = (1 << (1 << level)) - 1
            for _ in range(25):
                a = rng.randint(1, max_val)
                b = rng.randint(1, max_val)
                c = rng.randint(1, max_val)
                # Commutativity & distributivity
                self.assertEqual(poc.tower_mul(a, b, level), poc.tower_mul(b, a, level))
                lhs = poc.tower_mul(a, b ^ c, level)
                rhs = poc.tower_mul(a, b, level) ^ poc.tower_mul(a, c, level)
                self.assertEqual(lhs, rhs)
                # Multiplicative inverse
                inv_a = poc.tower_inv(a, level)
                self.assertEqual(poc.tower_mul(a, inv_a, level), 1)

    def test_subfield_packing_roundtrip(self) -> None:
        rng = random.Random(11)
        for sub_level in (0, 1, 2, 3):
            max_v = (1 << (1 << sub_level)) - 1
            vals = [rng.randint(0, max_v) for _ in range(64)]
            packed = poc.pack_subfield_vector(vals, sub_level=sub_level, ext_level=4)
            self.assertEqual(len(packed), 64 // (1 << (4 - sub_level)))
            unpacked = poc.unpack_subfield_vector(packed, sub_level=sub_level, ext_level=4, count=64)
            self.assertEqual(unpacked, vals)

    def test_binius_sumcheck_completeness_and_soundness(self) -> None:
        rng = random.Random(21)
        n = 32
        a_vec = [rng.randint(0, 255) for _ in range(n)]
        b_vec = [rng.randint(0, 255) for _ in range(n)]
        c_vec = [poc.tower_mul(a, b, 4) for a, b in zip(a_vec, b_vec)]
        proof, claimed = poc.prove_binius_sumcheck(a_vec, b_vec, c_vec, level=4)
        self.assertEqual(claimed, 0)
        self.assertTrue(poc.verify_binius_sumcheck(proof, claimed, a_vec, b_vec, c_vec, level=4))

        # Tamper with witness -> verifier must reject
        bad_b = list(b_vec)
        bad_b[3] ^= 1
        self.assertFalse(poc.verify_binius_sumcheck(proof, claimed, a_vec, bad_b, c_vec, level=4))


if __name__ == "__main__":
    unittest.main()
