#!/usr/bin/env python3
"""zkVM Continuations & Offline Memory Checking Simulator.

Implements:
1. A deterministic RISC-like register+RAM VM executing arithmetic, load/store,
   and loop instructions while emitting an execution trace and memory log.
2. Offline Read/Write Memory Checking (Spice / Lasso style): maintains
   Init Set (IS), Read Set (RS), Write Set (WS), and Final Set (FS) of
   (addr, val, timestamp) tuples and verifies the multiset grand-product
   invariant prod(IS) * prod(WS) == prod(RS) * prod(FS) over F_p at a
   Fiat-Shamir random challenge (gamma, alpha).
3. zkVM Continuations: partitions long execution traces into fixed-cycle
   segments (shards) that carry register/PC digests of their first and last state
   and a commitment to their memory log, and aggregates the per-segment grand
   products.

The receipts are computed in the clear: the SNARK that would prove each segment's
instructions and products is not modelled.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart

MOD = (1 << 31) - 1  # Mersenne prime 2^31 - 1


@dataclass(frozen=True)
class MemTuple:
    addr: int
    val: int
    ts: int


@dataclass
class TraceStep:
    cycle: int
    pc: int
    op: str
    start_hash: str  # PC and registers before the step
    regs_hash: str  # PC and registers after the step
    mem_read: MemTuple | None
    mem_write: MemTuple | None


def hash_state(pc: int, regs: Sequence[int]) -> str:
    h = hashlib.sha256(f"pc={pc}:".encode() + ",".join(str(r) for r in regs).encode())
    return h.hexdigest()[:16]


INITIAL_REGS = (0, 1, 7, 0)  # r0=acc, r3=tmp; r1 and r2 are not used by the program


def execute_zkvm_program(num_iters: int, mem_size: int = 16) -> Tuple[List[TraceStep], List[MemTuple], List[MemTuple]]:
    """Execute a stateful memory-intensive loop program on the toy zkVM.

    Program folds RAM[0..mem_size-1] into a running 16-bit sum and writes it back for
    `num_iters` iterations, producing dense reads and writes.
    """
    regs = list(INITIAL_REGS)
    mem = [i * 3 + 1 for i in range(mem_size)]
    ts = [0] * mem_size

    init_set = [MemTuple(addr=a, val=mem[a], ts=0) for a in range(mem_size)]
    trace: List[TraceStep] = []
    cycle = 0
    pc = 0
    state = hash_state(pc, regs)

    for step_idx in range(num_iters):
        addr = step_idx % mem_size
        # 1. LOAD r3, [addr]
        cycle += 1
        old_val = mem[addr]
        old_ts = ts[addr]
        new_ts = max(old_ts, cycle) + 1
        ts[addr] = new_ts
        regs[3] = old_val
        trace.append(
            TraceStep(
                cycle=cycle,
                pc=pc,
                op="LOAD",
                start_hash=state,
                regs_hash=hash_state(pc + 1, regs),
                mem_read=MemTuple(addr, old_val, old_ts),
                mem_write=MemTuple(addr, old_val, new_ts),
            )
        )
        state = trace[-1].regs_hash
        pc += 1

        # 2. ADD/MIX r0 = (r0 + r3 + step_idx) mod 65536
        cycle += 1
        regs[0] = (regs[0] + regs[3] + step_idx + 1) & 0xFFFF
        trace.append(
            TraceStep(
                cycle=cycle,
                pc=pc,
                op="MIX",
                start_hash=state,
                regs_hash=hash_state(pc + 1, regs),
                mem_read=None,
                mem_write=None,
            )
        )
        state = trace[-1].regs_hash
        pc += 1

        # 3. STORE [addr], r0
        cycle += 1
        prev_val = mem[addr]
        prev_ts = ts[addr]
        store_ts = max(prev_ts, cycle) + 1
        mem[addr] = regs[0]
        ts[addr] = store_ts
        trace.append(
            TraceStep(
                cycle=cycle,
                pc=pc,
                op="STORE",
                start_hash=state,
                regs_hash=hash_state(0, regs),
                mem_read=MemTuple(addr, prev_val, prev_ts),
                mem_write=MemTuple(addr, regs[0], store_ts),
            )
        )
        state = trace[-1].regs_hash
        pc = 0

    final_set = [MemTuple(addr=a, val=mem[a], ts=ts[a]) for a in range(mem_size)]
    return trace, init_set, final_set


def compress_tuple(t: MemTuple, alpha: int, gamma: int) -> int:
    """Fingerprinting H(addr, val, ts) = (addr + alpha*val + alpha^2*ts + gamma) mod MOD."""
    a2 = (alpha * alpha) % MOD
    return (t.addr + alpha * t.val + a2 * t.ts + gamma) % MOD


def grand_product(tuples: Sequence[MemTuple], alpha: int, gamma: int) -> int:
    acc = 1
    for t in tuples:
        acc = (acc * compress_tuple(t, alpha, gamma)) % MOD
    return acc


def commit_tuples(*sets: Sequence[MemTuple]) -> str:
    h = hashlib.sha256()
    for tuples in sets:
        h.update(f"[{len(tuples)}]".encode())
        for t in tuples:
            h.update(f"{t.addr},{t.val},{t.ts};".encode())
    return h.hexdigest()


def derive_mem_challenges(
    log_commits: Sequence[str], init_set: Sequence[MemTuple], final_set: Sequence[MemTuple]
) -> Tuple[int, int]:
    """Challenges for all segments, bound to every tuple of every memory log.

    With challenges known in advance, a false read could be balanced by a second one.
    """
    h = hashlib.sha256("|".join([*log_commits, commit_tuples(init_set, final_set)]).encode())
    d = h.digest()
    alpha = (int.from_bytes(d[:8], "big") % (MOD - 2)) + 2
    gamma = (int.from_bytes(d[8:16], "big") % (MOD - 2)) + 2
    return alpha, gamma


@dataclass
class SegmentReceipt:
    segment_id: int
    start_state: str
    end_state: str
    cycles: int
    log_commit: str
    rs_product: int
    ws_product: int
    prove_ms: float


def memory_log_is_well_formed(chunk: Sequence[TraceStep]) -> bool:
    """Local rules: each access writes back to the address it read, later than it read it,
    and a LOAD leaves the value unchanged."""
    for s in chunk:
        r, w = s.mem_read, s.mem_write
        if r is None and w is None:
            continue
        if r is None or w is None or r.addr != w.addr or w.ts <= r.ts:
            return False
        if s.op == "LOAD" and r.val != w.val:
            return False
    return True


def prove_continuations(
    trace: Sequence[TraceStep],
    init_set: Sequence[MemTuple],
    final_set: Sequence[MemTuple],
    segment_size: int,
) -> Tuple[List[SegmentReceipt], bool]:
    """Build one receipt per fixed-size segment and verify global memory consistency."""
    chunks = [trace[start : start + segment_size] for start in range(0, len(trace), segment_size)]
    logs = []
    commits: List[str] = []
    times: List[float] = []
    for chunk in chunks:
        t0 = time.perf_counter()
        if not memory_log_is_well_formed(chunk):
            return [], False
        rs = [s.mem_read for s in chunk if s.mem_read is not None]
        ws = [s.mem_write for s in chunk if s.mem_write is not None]
        logs.append((rs, ws))
        commits.append(commit_tuples(rs, ws))
        times.append((time.perf_counter() - t0) * 1000.0)

    alpha, gamma = derive_mem_challenges(commits, init_set, final_set)
    receipts: List[SegmentReceipt] = []
    for seg_id, (chunk, (rs, ws)) in enumerate(zip(chunks, logs)):
        t0 = time.perf_counter()
        rs_prod = grand_product(rs, alpha, gamma)
        ws_prod = grand_product(ws, alpha, gamma)
        times[seg_id] += (time.perf_counter() - t0) * 1000.0
        receipts.append(
            SegmentReceipt(
                segment_id=seg_id,
                start_state=chunk[0].start_hash,
                end_state=chunk[-1].regs_hash,
                cycles=len(chunk),
                log_commit=commits[seg_id],
                rs_product=rs_prod,
                ws_product=ws_prod,
                prove_ms=times[seg_id],
            )
        )
    return receipts, verify_continuations(receipts, init_set, final_set)


def verify_continuations(
    receipts: Sequence[SegmentReceipt],
    init_set: Sequence[MemTuple],
    final_set: Sequence[MemTuple],
) -> bool:
    """Verify state handoff chain and global offline memory-checking multiset equality."""
    if not receipts or receipts[0].start_state != hash_state(0, INITIAL_REGS):
        return False
    for i in range(1, len(receipts)):
        if receipts[i].start_state != receipts[i - 1].end_state:
            return False
    addrs = [t.addr for t in init_set]
    if len(set(addrs)) != len(addrs) or [t.addr for t in final_set] != addrs or any(t.ts != 0 for t in init_set):
        return False

    alpha, gamma = derive_mem_challenges([r.log_commit for r in receipts], init_set, final_set)
    total_rs = 1
    total_ws = 1
    for r in receipts:
        total_rs = (total_rs * r.rs_product) % MOD
        total_ws = (total_ws * r.ws_product) % MOD

    lhs = (grand_product(init_set, alpha, gamma) * total_ws) % MOD
    rhs = (total_rs * grand_product(final_set, alpha, gamma)) % MOD
    return lhs == rhs


PEAK_RAM_KB_PER_CYCLE = 4  # assumed size of the trace witness


def run_benchmarks() -> Dict[str, object]:
    """Benchmark monolithic vs continuation-sharded proving memory and parallel latency."""
    trace, init_set, final_set = execute_zkvm_program(num_iters=320, mem_size=16)  # 960 cycles

    rows = []
    for seg_size, label in [(960, "Monolithic (960)"), (240, "4 Shards (240)"), (120, "8 Shards (120)"), (60, "16 Shards (60)")]:
        receipts, ok = prove_continuations(trace, init_set, final_set, segment_size=seg_size)
        assert ok
        peak_segment_cycles = max(r.cycles for r in receipts)
        # With one worker per segment: the slowest segment, then the measured aggregation
        t0 = time.perf_counter()
        assert verify_continuations(receipts, init_set, final_set)
        aggregate_ms = (time.perf_counter() - t0) * 1000.0
        parallel_makespan_ms = max(r.prove_ms for r in receipts) + aggregate_ms
        total_cpu_ms = sum(r.prove_ms for r in receipts)
        peak_ram_kb = peak_segment_cycles * PEAK_RAM_KB_PER_CYCLE
        rows.append(
            {
                "label": label,
                "shards": len(receipts),
                "peak_cycles": peak_segment_cycles,
                "peak_ram_kb": peak_ram_kb,
                "parallel_ms": round(parallel_makespan_ms, 3),
                "total_cpu_ms": round(total_cpu_ms, 3),
            }
        )

    # Soundness check: forge a single memory read value
    tampered_trace = list(trace)
    orig = tampered_trace[3]
    assert orig.mem_read is not None and orig.mem_write is not None
    tampered_trace[3] = TraceStep(
        cycle=orig.cycle,
        pc=orig.pc,
        op=orig.op,
        start_hash=orig.start_hash,
        regs_hash=orig.regs_hash,
        mem_read=MemTuple(orig.mem_read.addr, orig.mem_read.val + 1, orig.mem_read.ts),
        mem_write=MemTuple(orig.mem_read.addr, orig.mem_read.val + 1, orig.mem_write.ts),
    )
    _, tampered_ok = prove_continuations(tampered_trace, init_set, final_set, segment_size=120)
    assert not tampered_ok

    charts_dir = Path(__file__).parent / "charts"
    bar_chart(
        title="zkVM Continuations: Estimated Peak Prover RAM by Shard Size",
        subtitle="960-cycle execution split into segments, at an assumed 4 KB of trace per cycle",
        labels=[r["label"] for r in rows],
        values=[r["peak_ram_kb"] for r in rows],
        y_label="Estimated Peak Prover RAM (KB)",
        out_path=charts_dir / "continuation_peak_ram.svg",
    )
    grouped_bar_chart(
        title="zkVM Continuations: Parallel Makespan vs Total CPU Time",
        subtitle="Segments run one after another; makespan = slowest segment + measured aggregation",
        categories=[r["label"] for r in rows],
        series=[
            ("Parallel Makespan (ms)", [r["parallel_ms"] for r in rows]),
            ("Total CPU Time (ms)", [r["total_cpu_ms"] for r in rows]),
        ],
        y_label="Time (ms)",
        out_path=charts_dir / "continuation_latency.svg",
    )

    return {
        "total_cycles": len(trace),
        "rows": rows,
        "forged_read_rejected": not tampered_ok,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
