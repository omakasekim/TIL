#!/usr/bin/env python3
"""PoC: eBPF Architecture — Static Verifier Diagnostics, netkit, BPF Tokens & bpf_arena.

Implements four core eBPF subsystems and benchmarks:
1. Mini BPF Register/Type Static Verifier comparing legacy raw register dumps vs.
   structured diagnostics (Reason / AT / Causal path / Suggestion).
2. Runtime CVE Mitigation: Killswitch short-circuit (breaks benign callers) vs.
   eBPF live-patch hook (blocks only exploit predicate with 0% benign drop).
3. Container Networking Datapath stand-in, timed in Python: `veth` (packet copy +
   per-CPU backlog queue) vs. `netkit` (direct peer dispatch without backlog hop).
4. `BPF Token` fine-grained capability scoping + `bpf_arena` zero-copy shared
   memoryview vs. user/kernel copy throughput benchmark.
"""

from __future__ import annotations

import json
import random
import sys
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


# ---------------------------------------------------------------------------
# 1. Mini eBPF Static Verifier: Legacy Dump vs. Structured Diagnostics
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BpfInsn:
    pc: int
    op: str  # "MOV_IMM", "MOV_PTR", "ADD", "CALL_KFUNC", "EXIT"
    dst: str
    src: str | int = 0
    kfunc: str = ""


@dataclass
class VerifierReport:
    accepted: bool
    legacy_log: str
    structured_diagnostic: Dict[str, str]


class MiniBpfVerifier:
    """Tracks register types (SCALAR vs PTR_TO_CTX/PTR_TO_MEM) & causal history."""

    KFUNC_CONTRACTS = {
        "bpf_cpumask_populate": ("r1", "PTR_TO_MEM", 16),
        "bpf_ringbuf_submit": ("r1", "PTR_TO_MEM", 8),
    }

    def verify(self, insns: List[BpfInsn]) -> VerifierReport:
        reg_type: Dict[str, str] = {"r1": "PTR_TO_CTX", "r10": "PTR_TO_STACK"}
        reg_origin: Dict[str, List[str]] = {"r1": ["entry: r1=PTR_TO_CTX"], "r10": ["entry: r10=PTR_TO_STACK"]}
        legacy_lines: List[str] = []

        def reject(insn: BpfInsn, log: str, diagnostic: str, reason: str, reg: str, suggestion: str) -> VerifierReport:
            legacy_lines.append(log)
            return VerifierReport(False, "\n".join(legacy_lines), {
                "diagnostic": f"Verification Failed: {diagnostic}",
                "reason": reason,
                "at": f"pc {insn.pc}: {insn.op} {insn.kfunc or insn.dst}",
                "causal_path": " -> ".join(reg_origin.get(reg, [])),
                "suggestion": suggestion,
            })

        for insn in insns:
            legacy_lines.append(f"{insn.pc}: ({insn.op}) {insn.dst}, {insn.src} ; regs={dict(reg_type)}")
            if insn.op == "MOV_IMM":
                prev = reg_type.get(insn.dst, "UNINIT")
                reg_type[insn.dst] = "SCALAR"
                reg_origin.setdefault(insn.dst, []).append(
                    f"pc {insn.pc}: {insn.dst} changed from {prev} to SCALAR ({insn.src})"
                )
            elif insn.op == "MOV_PTR":
                reg_type[insn.dst] = "PTR_TO_MEM"
                reg_origin.setdefault(insn.dst, []).append(f"pc {insn.pc}: {insn.dst} assigned PTR_TO_MEM")
            elif insn.op == "ADD":
                regs = [insn.dst] + ([insn.src] if isinstance(insn.src, str) else [])
                for reg in regs:
                    actual = reg_type.get(reg, "UNINIT")
                    if actual == "UNINIT":
                        return reject(insn, f"{reg} !read_ok", "Uninitialized Read",
                                      f"{reg} is read before it is written", reg, f"Set {reg} before pc {insn.pc}.")
                    if actual != "SCALAR":
                        return reject(insn, f"{reg} pointer arithmetic prohibited", "Pointer Arithmetic",
                                      f"{reg} is {actual}; the sum could point outside the object", reg,
                                      "Keep the pointer and the offset in separate registers.")
                reg_origin.setdefault(insn.dst, []).append(f"pc {insn.pc}: {insn.dst} += {insn.src}")
            elif insn.op == "CALL_KFUNC":
                if insn.kfunc not in self.KFUNC_CONTRACTS:
                    return reject(insn, f"calling invalid kernel function {insn.kfunc}", "Unknown kfunc",
                                  f"{insn.kfunc or '(no name)'} has no known contract", insn.dst,
                                  f"Call one of {sorted(self.KFUNC_CONTRACTS)}.")
                arg_reg, expected_type, size = self.KFUNC_CONTRACTS[insn.kfunc]
                actual = reg_type.get(arg_reg, "UNINIT")
                if actual != expected_type:
                    legacy_lines.append(f"R1 type={actual} expected={expected_type}")
                    diag = {
                        "diagnostic": f"Verification Failed: Call Type Safety: Invalid argument to {insn.kfunc}",
                        "reason": f"{arg_reg} does not satisfy kfunc contract: expects {size} bytes of {expected_type}, got {actual}",
                        "at": f"pc {insn.pc}: CALL_KFUNC {insn.kfunc}",
                        "causal_path": " -> ".join(reg_origin.get(arg_reg, [])),
                        "suggestion": f"Pass a verified {expected_type} (stack, map, or arena pointer) in {arg_reg} rather than {actual}.",
                    }
                    return VerifierReport(False, "\n".join(legacy_lines), diag)
                # Calling convention: a call destroys the caller-saved r1-r5 and returns in r0
                for reg in ("r1", "r2", "r3", "r4", "r5"):
                    if reg_type.pop(reg, None) is not None:
                        reg_origin[reg].append(f"pc {insn.pc}: {reg} clobbered by call to {insn.kfunc}")
                reg_type["r0"] = "SCALAR"
                reg_origin.setdefault("r0", []).append(f"pc {insn.pc}: r0 = return value of {insn.kfunc}")
            elif insn.op == "EXIT":
                if "r0" not in reg_type:
                    return reject(insn, "R0 !read_ok", "Uninitialized Read",
                                  "r0 holds no return value at EXIT", "r0", "Set r0 before EXIT.")
                return VerifierReport(True, "\n".join(legacy_lines), {"diagnostic": "OK"})
            else:
                return reject(insn, f"unknown opcode {insn.op}", "Unknown Instruction",
                              f"{insn.op} is not a known instruction", insn.dst,
                              "Use MOV_IMM, MOV_PTR, ADD, CALL_KFUNC or EXIT.")

        return VerifierReport(
            False,
            "\n".join(legacy_lines + ["fallthrough without EXIT"]),
            {"diagnostic": "Missing EXIT instruction", "reason": "Program does not terminate"},
        )


# ---------------------------------------------------------------------------
# 2. Live-Patching (eBPF) vs. Function Killswitch Availability Simulation
# ---------------------------------------------------------------------------

VULN_BUF_BYTES = 4096


def vulnerable_kernel_fn(length: int) -> str:
    """Toy kernel function with a missing bounds check on `length`."""
    return "CORRUPTED" if length > VULN_BUF_BYTES else "OK"


def simulate_cve_mitigation(
    total_requests: int = 10_000, exploit_ratio: float = 0.02, seed: int = 42
) -> Dict[str, Dict[str, float]]:
    """Send one request stream through a function short-circuit Killswitch and an eBPF live-patch."""
    exploits = int(total_requests * exploit_ratio)
    benign = total_requests - exploits
    if exploits <= 0 or benign <= 0:
        raise ValueError("need at least one exploit and one benign request")
    rng = random.Random(seed)
    lengths = [rng.randint(VULN_BUF_BYTES + 1, 1 << 20) for _ in range(exploits)]
    lengths += [rng.randint(0, VULN_BUF_BYTES) for _ in range(benign)]
    rng.shuffle(lengths)

    hooks = {
        # Killswitch: returns -EPERM on every call to the vulnerable kernel function
        "killswitch": lambda length: False,
        # eBPF live-patch: inspects the argument in the hook, drops only out-of-range input
        "ebpf_livepatch": lambda length: length <= VULN_BUF_BYTES,
    }
    results: Dict[str, Dict[str, float]] = {}
    for name, allow in hooks.items():
        outcomes = [vulnerable_kernel_fn(n) if allow(n) else "EPERM" for n in lengths]
        results[name] = {
            "exploit_block_rate_pct": round((exploits - outcomes.count("CORRUPTED")) / exploits * 100.0, 2),
            "benign_availability_pct": round(outcomes.count("OK") / benign * 100.0, 2),
        }
    return results


# ---------------------------------------------------------------------------
# 3. Container Datapath: veth (per-CPU backlog) vs. netkit (direct peer)
# ---------------------------------------------------------------------------

def bench_veth_vs_netkit(num_packets: int = 40_000) -> Dict[str, float]:
    """Time a Python stand-in for both paths: copy + backlog queue (veth) vs. direct hop (netkit)."""
    # bytearray, because copying an immutable bytes object returns the same object
    pkt = bytearray(b"\x45\x00" + b"\xab" * 1498)

    # veth model: pod -> veth_tx -> per-CPU backlog queue (copy/clone skb) -> softirq dequeue -> eth0
    backlog: deque[bytearray] = deque()
    t0 = time.perf_counter()
    veth_bytes = 0
    for _ in range(num_packets):
        skb_clone = pkt[:]  # bytearray slice: a real 1,500-byte copy
        backlog.append(skb_clone)
        item = backlog.popleft()
        veth_bytes += len(item)
    veth_s = time.perf_counter() - t0

    # netkit model: pod -> netkit direct BPF peer redirect -> eth0 (no backlog queue/clone)
    mv = memoryview(pkt)
    t1 = time.perf_counter()
    netkit_bytes = 0
    for _ in range(num_packets):
        netkit_bytes += len(mv)
    netkit_s = time.perf_counter() - t1

    assert veth_bytes == netkit_bytes
    veth_kpps = round((num_packets / veth_s) / 1000.0, 1)
    netkit_kpps = round((num_packets / netkit_s) / 1000.0, 1)
    return {
        "veth_us_per_pkt": round((veth_s / num_packets) * 1e6, 3),
        "netkit_us_per_pkt": round((netkit_s / num_packets) * 1e6, 3),
        "veth_kpps": veth_kpps,
        "netkit_kpps": netkit_kpps,
    }


# ---------------------------------------------------------------------------
# 4. BPF Tokens & bpf_arena Zero-Copy Benchmark
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BpfToken:
    allowed_cmds: Set[str]
    allowed_prog_types: Set[str]
    allowed_map_types: Set[str]

    def authorize(self, cmd: str, prog_type: str | None = None, map_type: str | None = None) -> bool:
        if cmd not in self.allowed_cmds:
            return False
        if prog_type is not None and prog_type not in self.allowed_prog_types:
            return False
        if map_type is not None and map_type not in self.allowed_map_types:
            return False
        return True


def bench_bpf_arena_zerocopy(buf_size: int = 262_144, iterations: int = 400) -> Dict[str, float]:
    """Compare traditional map copy_to_user vs. bpf_arena shared-page zero-copy."""
    backing = bytearray(buf_size)
    backing[0] = 0x5A
    backing[-1] = 0xA5

    t0 = time.perf_counter()
    c_sum = 0
    for _ in range(iterations):
        copied = bytes(backing)  # copy_to_user
        c_sum += copied[0] + copied[-1]
    copy_ms = (time.perf_counter() - t0) * 1000.0

    arena_view = memoryview(backing)  # shared page zero-copy
    t1 = time.perf_counter()
    a_sum = 0
    for _ in range(iterations):
        a_sum += arena_view[0] + arena_view[-1]
    arena_ms = (time.perf_counter() - t1) * 1000.0

    assert c_sum == a_sum
    return {
        "copy_map_ms": round(copy_ms, 3),
        "bpf_arena_zerocopy_ms": round(arena_ms, 3),
        "speedup_x": round(copy_ms / max(arena_ms, 1e-6), 1),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    verifier = MiniBpfVerifier()
    bad_prog = [
        BpfInsn(0, "MOV_IMM", "r1", 42),
        BpfInsn(1, "CALL_KFUNC", "r0", kfunc="bpf_cpumask_populate"),
        BpfInsn(2, "EXIT", "r0"),
    ]
    v_report = verifier.verify(bad_prog)

    mit = simulate_cve_mitigation()
    net = bench_veth_vs_netkit()
    arena = bench_bpf_arena_zerocopy()

    grouped_bar_chart(
        title="Runtime CVE Mitigation: Function Killswitch vs. eBPF Live-Patching",
        subtitle="Both block 100% of exploit inputs, but eBPF preserves 100% benign service availability",
        categories=["Exploit Block Rate (%)", "Benign Availability (%)"],
        series=[
            ("Killswitch", [mit["killswitch"]["exploit_block_rate_pct"], mit["killswitch"]["benign_availability_pct"]]),
            ("eBPF Live-Patch", [mit["ebpf_livepatch"]["exploit_block_rate_pct"], mit["ebpf_livepatch"]["benign_availability_pct"]]),
        ],
        y_label="Percentage (%)",
        out_path=out_dir / "killswitch_vs_ebpf_livepatch.svg",
    )

    bar_chart(
        title="Container Packet Pipeline Throughput: veth Backlog vs. netkit Direct",
        subtitle="Eliminating per-CPU backlog queue & skb copy dramatically improves packet rate",
        labels=["veth (backlog queue)", "netkit (direct peer)"],
        values=[net["veth_kpps"], net["netkit_kpps"]],
        y_label="Throughput (Kpps)",
        out_path=out_dir / "veth_vs_netkit_throughput.svg",
        colors=["#f59e0b", "#38bdf8"],
    )

    bar_chart(
        title="User-Kernel Shared Data Transfer: Map Copy vs. bpf_arena Zero-Copy",
        subtitle=f"400 iterations of 256 KB buffer access ({arena['speedup_x']}x faster with shared pages)",
        labels=["Traditional Map Copy", "bpf_arena (Zero-Copy)"],
        values=[arena["copy_map_ms"], arena["bpf_arena_zerocopy_ms"]],
        y_label="Elapsed Time (ms)",
        out_path=out_dir / "bpf_arena_zerocopy.svg",
        colors=["#f43f5e", "#34d399"],
    )

    return {
        "verifier_structured_diagnostic": v_report.structured_diagnostic,
        "cve_mitigation": mit,
        "datapath": net,
        "bpf_arena": arena,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
