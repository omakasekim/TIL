"""Unit tests for PhD-Y2: Lookup Arguments (Plookup vs LogUp)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("zk_lookup_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestLookupArguments(unittest.TestCase):
    def test_plookup_accepts_valid_and_rejects_out_of_table(self) -> None:
        table = [10, 20, 30, 40, 50]
        valid_f = [30, 10, 30, 50, 20]
        proof = poc.plookup_prove(valid_f, table)
        self.assertTrue(poc.plookup_verify(valid_f, table, proof))

        invalid_f = [30, 10, 999, 50, 20]
        bad_proof = poc.plookup_prove(invalid_f, table)
        self.assertFalse(poc.plookup_verify(invalid_f, table, bad_proof))

    def test_logup_accepts_valid_and_rejects_invalid_or_bad_multiplicity(self) -> None:
        table = [1, 2, 3, 4, 5, 6, 7, 8]
        cols = [[2, 2, 5, 7], [1, 7, 8, 2]]
        proof = poc.logup_prove(cols, table)
        self.assertTrue(poc.logup_verify(cols, table, proof))
        self.assertEqual(proof.multiplicities, [1, 3, 0, 0, 1, 0, 2, 1])

        # Out-of-table entry
        bad_cols = [[2, 99, 5, 7], [1, 7, 8, 2]]
        bad_proof = poc.logup_prove(bad_cols, table)
        self.assertFalse(poc.logup_verify(bad_cols, table, bad_proof))

        # Forged multiplicities
        wrong_m = [1, 2, 1, 0, 1, 0, 2, 1]
        forged = poc.logup_prove(cols, table, override_multiplicities=wrong_m)
        self.assertFalse(poc.logup_verify(cols, table, forged))

    def test_montgomery_batch_inversion_matches_individual(self) -> None:
        vals = [3, 19, 101, 4099, 999983]
        invs, muls = poc.batch_invert(vals)
        self.assertEqual(muls, 3 * (len(vals) - 1))
        for v, inv_v in zip(vals, invs):
            self.assertEqual((v * inv_v) % poc.P, 1)


if __name__ == "__main__":
    unittest.main()
