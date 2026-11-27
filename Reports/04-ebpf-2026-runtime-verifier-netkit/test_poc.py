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


if __name__ == "__main__":
    unittest.main()
