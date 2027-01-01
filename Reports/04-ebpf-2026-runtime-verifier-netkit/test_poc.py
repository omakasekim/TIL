"""Unit tests for eBPF Architecture PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("r04_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestEbpfPoC(unittest.TestCase):
    def test_verifier_rejects_scalar_for_ptr_kfunc_with_causal_diagnostic(self) -> None:
        v = poc.MiniBpfVerifier()
        bad = [
            poc.BpfInsn(0, "MOV_IMM", "r1", 99),
            poc.BpfInsn(1, "CALL_KFUNC", "r0", kfunc="bpf_cpumask_populate"),
            poc.BpfInsn(2, "EXIT", "r0"),
        ]
        rep = v.verify(bad)
        self.assertFalse(rep.accepted)
        self.assertIn("PTR_TO_MEM", rep.structured_diagnostic["reason"])
        self.assertIn("changed from PTR_TO_CTX to SCALAR", rep.structured_diagnostic["causal_path"])

    def test_verifier_accepts_valid_ptr_program(self) -> None:
        v = poc.MiniBpfVerifier()
        good = [
            poc.BpfInsn(0, "MOV_PTR", "r1"),
            poc.BpfInsn(1, "CALL_KFUNC", "r0", kfunc="bpf_cpumask_populate"),
            poc.BpfInsn(2, "EXIT", "r0"),
        ]
        self.assertTrue(v.verify(good).accepted)

    def test_bpf_token_scoping(self) -> None:
        tok = poc.BpfToken(
            allowed_cmds={"PROG_LOAD", "MAP_CREATE"},
            allowed_prog_types={"SCHED_CLS"},
            allowed_map_types={"HASH", "ARENA"},
        )
        self.assertTrue(tok.authorize("PROG_LOAD", prog_type="SCHED_CLS"))
        self.assertFalse(tok.authorize("PROG_LOAD", prog_type="KPROBE"))
        self.assertFalse(tok.authorize("BTF_LOAD"))

    def test_netkit_and_arena_faster_than_legacy_paths(self) -> None:
        net = poc.bench_veth_vs_netkit(num_packets=5000)
        self.assertGreater(net["netkit_kpps"], net["veth_kpps"])
        arena = poc.bench_bpf_arena_zerocopy(buf_size=65_536, iterations=100)
        self.assertLess(arena["bpf_arena_zerocopy_ms"], arena["copy_map_ms"])

    def test_verifier_rejects_argument_register_reused_after_call(self) -> None:
        I = poc.BpfInsn
        rep = poc.MiniBpfVerifier().verify([
            I(0, "MOV_PTR", "r1"),
            I(1, "CALL_KFUNC", "r0", kfunc="bpf_ringbuf_submit"),
            I(2, "CALL_KFUNC", "r0", kfunc="bpf_ringbuf_submit"),
            I(3, "EXIT", "r0"),
        ])
        self.assertFalse(rep.accepted)
        self.assertIn("got UNINIT", rep.structured_diagnostic["reason"])
        self.assertIn("clobbered", rep.structured_diagnostic["causal_path"])

    def test_verifier_rejects_unset_registers_pointer_sums_and_unknown_input(self) -> None:
        I = poc.BpfInsn
        v = poc.MiniBpfVerifier()
        zero = I(0, "MOV_IMM", "r0", 0)
        for prog, word in (
            ([I(0, "EXIT", "r0")], "Uninitialized"),
            ([zero, I(1, "ADD", "r0", "r7"), I(2, "EXIT", "r0")], "Uninitialized"),
            ([zero, I(1, "ADD", "r1", "r0"), I(2, "EXIT", "r0")], "Pointer Arithmetic"),
            ([zero, I(1, "JUMP", "r0"), I(2, "EXIT", "r0")], "Unknown Instruction"),
            ([zero, I(1, "CALL_KFUNC", "r0", kfunc="nope"), I(2, "EXIT", "r0")], "Unknown kfunc"),
        ):
            rep = v.verify(prog)
            self.assertFalse(rep.accepted, prog)
            self.assertIn(word, rep.structured_diagnostic["diagnostic"])
        self.assertTrue(v.verify([zero, I(1, "ADD", "r0", 5), I(2, "EXIT", "r0")]).accepted)

    def test_mitigation_rates_come_from_running_the_requests(self) -> None:
        full = poc.simulate_cve_mitigation(1000, 0.1)
        self.assertEqual(full["ebpf_livepatch"], {"exploit_block_rate_pct": 100.0, "benign_availability_pct": 100.0})
        self.assertEqual(full["killswitch"], {"exploit_block_rate_pct": 100.0, "benign_availability_pct": 0.0})
        original = poc.vulnerable_kernel_fn
        poc.vulnerable_kernel_fn = lambda length: "CORRUPTED"  # a bug the hook does not cover
        try:
            broken = poc.simulate_cve_mitigation(1000, 0.1)
        finally:
            poc.vulnerable_kernel_fn = original
        self.assertEqual(broken["ebpf_livepatch"]["benign_availability_pct"], 0.0)


if __name__ == "__main__":
    unittest.main()
