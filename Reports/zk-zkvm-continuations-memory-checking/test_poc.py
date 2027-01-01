"""Unit tests for zkVM Continuations & Offline Memory Checking PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from dataclasses import replace
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd5_zkvm_cont_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestZkVMContinuations(unittest.TestCase):
    def test_valid_continuations_pass_all_shard_sizes(self) -> None:
        trace, init_set, final_set = poc.execute_zkvm_program(num_iters=64, mem_size=8)
        for seg_size in (192, 64, 32, 16):
            receipts, ok = poc.prove_continuations(trace, init_set, final_set, segment_size=seg_size)
            self.assertTrue(ok)
            self.assertEqual(sum(r.cycles for r in receipts), len(trace))

    @staticmethod
    def _with_access(step: poc.TraceStep, read_val: int, write_val: int) -> poc.TraceStep:
        """The same step with other values in its memory read and write."""
        assert step.mem_read is not None and step.mem_write is not None
        return replace(
            step, mem_read=replace(step.mem_read, val=read_val), mem_write=replace(step.mem_write, val=write_val)
        )

    def test_forged_memory_read_is_rejected(self) -> None:
        trace, init_set, final_set = poc.execute_zkvm_program(num_iters=32, mem_size=8)
        for index, step in enumerate(trace):
            if step.op != "LOAD":
                continue
            assert step.mem_read is not None
            bad = list(trace)
            bad[index] = self._with_access(step, step.mem_read.val + 99, step.mem_read.val + 99)
            _, ok = poc.prove_continuations(bad, init_set, final_set, segment_size=24)
            self.assertFalse(ok, index)

    def test_load_cannot_change_memory(self) -> None:
        # A LOAD that writes back another value keeps all four sets balanced when the next
        # read of that address sees the new value, so it needs a rule of its own.
        trace, init_set, final_set = poc.execute_zkvm_program(num_iters=8, mem_size=8)
        bad = list(trace)
        load, store = bad[0], bad[2]
        assert load.mem_read is not None and store.mem_read is not None and store.mem_write is not None
        bad[0] = self._with_access(load, load.mem_read.val, 777)
        bad[2] = self._with_access(store, 777, store.mem_write.val)
        _, ok = poc.prove_continuations(bad, init_set, final_set, segment_size=24)
        self.assertFalse(ok)

    def test_challenges_depend_on_every_memory_access(self) -> None:
        trace, init_set, final_set = poc.execute_zkvm_program(num_iters=16, mem_size=8)
        receipts, _ = poc.prove_continuations(trace, init_set, final_set, segment_size=12)
        commits = [r.log_commit for r in receipts]
        honest = poc.derive_mem_challenges(commits, init_set, final_set)
        last = trace[-1]
        assert last.mem_read is not None and last.mem_write is not None
        changed = [*trace[:-1], self._with_access(last, last.mem_read.val + 1, last.mem_write.val)]
        reads = [s.mem_read for s in changed[-12:] if s.mem_read is not None]
        writes = [s.mem_write for s in changed[-12:] if s.mem_write is not None]
        commits[-1] = poc.commit_tuples(reads, writes)
        self.assertNotEqual(poc.derive_mem_challenges(commits, init_set, final_set), honest)

    def test_broken_state_handoff_between_segments_is_rejected(self) -> None:
        trace, init_set, final_set = poc.execute_zkvm_program(num_iters=32, mem_size=8)
        receipts, ok = poc.prove_continuations(trace, init_set, final_set, segment_size=24)
        self.assertTrue(ok)
        self.assertTrue(poc.verify_continuations(receipts, init_set, final_set))
        receipts[1].start_state = "deadbeef00000000"
        self.assertFalse(poc.verify_continuations(receipts, init_set, final_set))

    def test_segment_started_from_other_registers_is_rejected(self) -> None:
        # The second segment claims to start from a state the first one did not reach
        trace, init_set, final_set = poc.execute_zkvm_program(num_iters=32, mem_size=8)
        for index in (0, 24):
            bad = list(trace)
            bad[index] = replace(bad[index], start_hash=poc.hash_state(0, [1, 2, 3, 4]))
            _, ok = poc.prove_continuations(bad, init_set, final_set, segment_size=24)
            self.assertFalse(ok, index)


if __name__ == "__main__":
    unittest.main()
