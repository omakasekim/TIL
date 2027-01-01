"""Unit tests for Persistent Memory (PMEM) Crash Consistency PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_pmem_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestPMEMCrashConsistency(unittest.TestCase):
    def test_strict_undo_log_achieves_zero_corruption_while_naive_corrupts(self) -> None:
        r_naive = poc.check_crash_consistency("naive_inplace")
        r_nofence = poc.check_crash_consistency("clwb_no_sfence")
        r_strict = poc.check_crash_consistency("undo_log_clwb_sfence")

        self.assertGreater(r_naive["corrupted_states"], 0)
        self.assertGreater(r_nofence["corrupted_states"], 0)
        self.assertEqual(r_strict["corrupted_states"], 0)
        self.assertEqual(r_strict["corruption_rate_pct"], 0.0)

    def test_store_after_clwb_is_not_made_durable_by_sfence(self) -> None:
        dev = poc.PMEMDevice(nvm={"x": 0})
        dev.store("x", 1)
        dev.clwb("x")
        dev.store("x", 2)
        dev.sfence()
        self.assertEqual(dev.nvm["x"], 1)
        self.assertEqual(dev.read("x"), 2)

    def test_crash_images_include_values_overwritten_in_the_cache(self) -> None:
        # The line may be evicted between the two stores, so 1 is a possible NVM value.
        trace = [poc.PMEMTraceOp("STORE", "x", 1), poc.PMEMTraceOp("STORE", "x", 2)]
        self.assertEqual([img["x"] for img in poc.crash_images(trace, {"x": 0})], [0, 1, 0, 1, 2])
        trace += [poc.PMEMTraceOp("CLWB", "x"), poc.PMEMTraceOp("SFENCE")]
        self.assertEqual([img["x"] for img in poc.crash_images(trace, {"x": 0})][-1:], [2])
        # A value stored twice does not make two images
        trace = [poc.PMEMTraceOp("STORE", "x", 1), poc.PMEMTraceOp("STORE", "x", 0)]
        self.assertEqual([img["x"] for img in poc.crash_images(trace, {"x": 0})], [0, 1, 0, 1])

    def test_dropping_any_fence_or_clwb_before_the_commit_is_caught(self) -> None:
        init = {"acct_a": 1000, "acct_b": 1000, "undo_valid": 0, "undo_a": 0, "undo_b": 0}
        ops = poc.execute_transfer("undo_log_clwb_sfence").ops

        def torn(trace: list) -> bool:
            states = (poc.recover_nvm(img) for img in poc.crash_images(trace, init))
            return any((s["acct_a"], s["acct_b"]) not in ((1000, 1000), (900, 1100)) for s in states)

        self.assertFalse(torn(ops))
        commit = max(i for i, op in enumerate(ops) if op.kind == "STORE")
        barriers = [i for i, op in enumerate(ops[:commit]) if op.kind != "STORE"]
        self.assertEqual(len(barriers), 8)
        for i in barriers:
            self.assertTrue(torn(ops[:i] + ops[i + 1 :]), f"missing {ops[i]} went unnoticed")


if __name__ == "__main__":
    unittest.main()
