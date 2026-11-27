"""Unit tests for zkVM Continuations & Offline Memory Checking PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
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

    def test_forged_memory_read_is_rejected(self) -> None:
        trace, init_set, final_set = poc.execute_zkvm_program(num_iters=32, mem_size=8)
        bad = list(trace)
        s = bad[0]
        assert s.mem_read is not None
        bad[0] = poc.TraceStep(
            cycle=s.cycle,
            pc=s.pc,
            op=s.op,
            regs_hash=s.regs_hash,
            mem_read=poc.MemTuple(s.mem_read.addr, s.mem_read.val + 99, s.mem_read.ts),
            mem_write=s.mem_write,
        )
        _, ok = poc.prove_continuations(bad, init_set, final_set, segment_size=24)
        self.assertFalse(ok)

    def test_broken_state_handoff_between_segments_is_rejected(self) -> None:
        trace, init_set, final_set = poc.execute_zkvm_program(num_iters=32, mem_size=8)
        receipts, ok = poc.prove_continuations(trace, init_set, final_set, segment_size=24)
        self.assertTrue(ok)
        alpha, gamma = poc.derive_mem_challenges(f"zkvm-cont:{len(trace)}:{len(init_set)}")
        receipts[1].start_state = "deadbeef00000000"
        self.assertFalse(poc.verify_continuations(receipts, init_set, final_set, alpha, gamma))


if __name__ == "__main__":
    unittest.main()
