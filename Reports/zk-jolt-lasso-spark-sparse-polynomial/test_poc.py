"""Unit tests for Jolt/Lasso Lookup Argument & Spark Sparse Polynomial Commitment."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_lasso_spark_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestLassoSpark(unittest.TestCase):
    def test_lasso_16bit_xor_verifies_and_rejects_tampering(self) -> None:
        rng = random.Random(7)
        queries = [(rng.randrange(1 << 16), rng.randrange(1 << 16)) for _ in range(32)]
        ok_stats = poc.lasso_prove_and_verify_xor(16, 4, queries, tamper_read=False)
        self.assertTrue(ok_stats.verified)
        self.assertEqual(ok_stats.num_subtables, 4)
        self.assertLess(ok_stats.prover_commits, ok_stats.naive_table_commits)

        bad_stats = poc.lasso_prove_and_verify_xor(16, 4, queries, tamper_read=True)
        self.assertFalse(bad_stats.verified)

    def test_spark_sparse_mle_matches_reference(self) -> None:
        rng = random.Random(11)
        log_n = 12
        entries = [(idx, rng.randrange(1, 500)) for idx in rng.sample(range(1 << log_n), 40)]
        pt = [rng.randrange(1, poc.MOD) for _ in range(log_n)]
        val_spark, work, ok = poc.spark_sparse_mle_eval(log_n, entries, pt)
        val_ref = poc.dense_mle_eval_direct(log_n, entries, pt)
        self.assertTrue(ok)
        self.assertEqual(val_spark, val_ref)
        self.assertLess(work, 1 << log_n)


if __name__ == "__main__":
    unittest.main()
