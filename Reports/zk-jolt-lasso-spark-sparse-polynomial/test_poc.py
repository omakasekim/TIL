"""Unit tests for Jolt/Lasso Lookup Argument & Spark Sparse Polynomial Commitment."""

from __future__ import annotations

import copy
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

    def test_lasso_verifier_rejects_every_altered_claim(self) -> None:
        queries = [(17, 42), (99, 13), (17, 42)]
        honest = poc.lasso_prove_xor(8, 4, queries)
        self.assertTrue(poc.lasso_verify_xor(8, 4, queries, honest))
        self.assertEqual(honest.outputs, [17 ^ 42, 99 ^ 13, 17 ^ 42])
        for change in ("output", "value", "value and output", "timestamp", "count", "modulus"):
            bad = copy.deepcopy(honest)
            val, ts = bad.reads[1][2]
            if "output" in change:
                bad.outputs[2] ^= 1 << 4
            if "value" in change:
                bad.reads[1][2] = (val ^ 1, ts)
            if change == "timestamp":
                bad.reads[1][2] = (val, ts + 1)
            if change == "modulus":
                bad.reads[1][2] = (val + poc.MOD, ts)
                bad.outputs[2] += poc.MOD << 4
            if change == "count":
                bad.finals[0][0] += 1
            self.assertFalse(poc.lasso_verify_xor(8, 4, queries, bad), change)

    def test_challenges_depend_on_the_claimed_reads(self) -> None:
        # With challenges fixed in advance, a false read can be balanced by solving one
        # linear equation for a second false read.
        queries = [(1, 2), (3, 9)]
        honest = poc.lasso_prove_xor(4, 4, queries)
        gamma, tau = poc.fs_pair("lasso-4-4", queries, honest.outputs, *honest.reads, *honest.finals)
        addrs = poc._chunk_addresses(4, 0, queries)
        table = poc.build_xor_subtable(4)
        g2 = gamma * gamma % poc.MOD
        reads = [(v, t) for v, t in honest.reads[0]]

        def ratio(addr: int, value: int) -> int:
            """Write term divided by read term for a read at timestamp 0."""
            base = (addr + gamma * value - tau) % poc.MOD
            return (base + g2) * pow(base, -1, poc.MOD) % poc.MOD

        false_value = reads[0][0] + 1
        target = ratio(addrs[0], reads[0][0]) * ratio(addrs[1], reads[1][0]) % poc.MOD
        needed = target * pow(ratio(addrs[0], false_value), -1, poc.MOD) % poc.MOD
        base = g2 * pow(needed - 1, -1, poc.MOD)
        other = (base - addrs[1] + tau) * pow(gamma, -1, poc.MOD) % poc.MOD
        forged_reads = [(false_value, 0), (other, 0)]
        self.assertTrue(poc.check_reads(table, addrs, forged_reads, honest.finals[0], gamma, tau))
        forged = poc.LassoProof([false_value, other], [forged_reads], honest.finals)
        self.assertFalse(poc.lasso_verify_xor(4, 4, queries, forged))

    def test_spark_verifier_rejects_altered_claims(self) -> None:
        rng = random.Random(4)
        entries = [(idx, rng.randrange(1, 500)) for idx in rng.sample(range(1 << 10), 20)]
        point = [rng.randrange(1, poc.MOD) for _ in range(10)]
        honest = poc.spark_prove(10, entries, point)
        self.assertTrue(poc.spark_verify(10, entries, point, honest))
        bad_value = copy.deepcopy(honest)
        bad_value.value = (bad_value.value + 1) % poc.MOD
        bad_read = copy.deepcopy(honest)
        eq, ts = bad_read.reads_lo[3]
        bad_read.reads_lo[3] = ((eq + 1) % poc.MOD, ts)
        bad_read.value = (honest.value + entries[3][1] * honest.reads_hi[3][0]) % poc.MOD
        for bad in (bad_value, bad_read):
            self.assertFalse(poc.spark_verify(10, entries, point, bad))


if __name__ == "__main__":
    unittest.main()
