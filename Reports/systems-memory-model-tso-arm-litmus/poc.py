#!/usr/bin/env python3
"""PhD Year 2: Weak Memory Models (SC vs x86-TSO vs ARMv8) & Litmus Test Verifier.

Implements an operational state-space explorer for concurrent memory models:
- SC (Sequential Consistency): global shared memory, atomic program-order steps
- x86-TSO (Total Store Order): per-core FIFO store buffers with store-load
  forwarding and MFENCE buffer drain (allows SB, forbids MP/LB/IRIW)
- ARM / Relaxed (Non-MCA): out-of-order independent load/store execution and
  per-core asynchronous write propagation with DMB full barriers (allows SB, MP,
  LB, IRIW unless fenced). Writes to one address reach every core in one order.
- Exhaustively explores all reachable final register outcomes for the 4 classic
  litmus tests: SB (Store Buffering), MP (Message Passing), LB (Load Buffering),
  and IRIW (Independent Reads of Independent Writes).
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


@dataclass(frozen=True)
class Inst:
    op: str  # "ST", "LD", "FENCE"
    addr: str = ""
    val: int = 0
    reg: str = ""


Program = Tuple[Tuple[Inst, ...], ...]


def explore_sc(prog: Program) -> Tuple[Set[Tuple[Tuple[str, int], ...]], int]:
    """Exhaustive DFS over Sequential Consistency (SC) interleavings."""
    n_threads = len(prog)
    init_pcs = (0,) * n_threads
    init_mem: Tuple[Tuple[str, int], ...] = ()
    init_regs: Tuple[Tuple[str, int], ...] = ()
    visited: Set[Tuple[Tuple[int, ...], Tuple[Tuple[str, int], ...], Tuple[Tuple[str, int], ...]]] = set()
    outcomes: Set[Tuple[Tuple[str, int], ...]] = set()
    stack = [(init_pcs, init_mem, init_regs)]

    while stack:
        pcs, mem, regs = stack.pop()
        state = (pcs, mem, regs)
        if state in visited:
            continue
        visited.add(state)

        if all(pcs[t] == len(prog[t]) for t in range(n_threads)):
            outcomes.add(regs)
            continue

        mem_d = dict(mem)
        regs_d = dict(regs)
        for t in range(n_threads):
            if pcs[t] >= len(prog[t]):
                continue
            inst = prog[t][pcs[t]]
            nxt_pcs = pcs[:t] + (pcs[t] + 1,) + pcs[t + 1 :]
            if inst.op == "ST":
                m2 = dict(mem_d)
                m2[inst.addr] = inst.val
                stack.append((nxt_pcs, tuple(sorted(m2.items())), regs))
            elif inst.op == "LD":
                r2 = dict(regs_d)
                r2[inst.reg] = mem_d.get(inst.addr, 0)
                stack.append((nxt_pcs, mem, tuple(sorted(r2.items()))))
            else:  # FENCE is no-op under SC
                stack.append((nxt_pcs, mem, regs))

    return outcomes, len(visited)


def explore_tso(prog: Program) -> Tuple[Set[Tuple[Tuple[str, int], ...]], int]:
    """Exhaustive DFS over x86-TSO (per-core FIFO store buffers + store forwarding + MFENCE)."""
    n_threads = len(prog)
    init_pcs = (0,) * n_threads
    init_bufs: Tuple[Tuple[Tuple[str, int], ...], ...] = ((),) * n_threads
    init_mem: Tuple[Tuple[str, int], ...] = ()
    init_regs: Tuple[Tuple[str, int], ...] = ()
    visited: Set[object] = set()
    outcomes: Set[Tuple[Tuple[str, int], ...]] = set()
    stack = [(init_pcs, init_bufs, init_mem, init_regs)]

    while stack:
        pcs, bufs, mem, regs = stack.pop()
        state = (pcs, bufs, mem, regs)
        if state in visited:
            continue
        visited.add(state)

        if all(pcs[t] == len(prog[t]) for t in range(n_threads)) and all(len(b) == 0 for b in bufs):
            outcomes.add(regs)
            continue

        mem_d = dict(mem)
        regs_d = dict(regs)

        # Transition 1: Memory subsystem flushes oldest buffered store from any core
        for t in range(n_threads):
            if bufs[t]:
                addr, val = bufs[t][0]
                m2 = dict(mem_d)
                m2[addr] = val
                nxt_bufs = bufs[:t] + (bufs[t][1:],) + bufs[t + 1 :]
                stack.append((pcs, nxt_bufs, tuple(sorted(m2.items())), regs))

        # Transition 2: Core t executes its next instruction
        for t in range(n_threads):
            if pcs[t] >= len(prog[t]):
                continue
            inst = prog[t][pcs[t]]
            nxt_pcs = pcs[:t] + (pcs[t] + 1,) + pcs[t + 1 :]
            if inst.op == "ST":
                # Enqueue into core t's FIFO store buffer
                nxt_bufs = bufs[:t] + (bufs[t] + ((inst.addr, inst.val),),) + bufs[t + 1 :]
                stack.append((nxt_pcs, nxt_bufs, mem, regs))
            elif inst.op == "LD":
                # Store-buffer forwarding: check core t's buffer newest-to-oldest, else global mem
                val = mem_d.get(inst.addr, 0)
                for b_addr, b_val in reversed(bufs[t]):
                    if b_addr == inst.addr:
                        val = b_val
                        break
                r2 = dict(regs_d)
                r2[inst.reg] = val
                stack.append((nxt_pcs, bufs, mem, tuple(sorted(r2.items()))))
            elif inst.op == "FENCE":
                # MFENCE only retires when core t's store buffer is completely empty
                if len(bufs[t]) == 0:
                    stack.append((nxt_pcs, bufs, mem, regs))

    return outcomes, len(visited)


def explore_arm_relaxed(prog: Program) -> Tuple[Set[Tuple[Tuple[str, int], ...]], int]:
    """Exhaustive DFS over an ARMv8 / Non-MCA Relaxed operational model.

    Features:
    - Out-of-order issue of instructions within a thread across non-conflicting addresses
      (respecting DMB fences as full issue/visibility barriers and same-address coherence)
    - Non-multi-copy-atomic (Non-MCA) write propagation: each issued store propagates
      independently to each thread's local coherence view (so IRIW is observable!)
    - Per-address coherence: stores to one address are numbered in issue order, and a view
      never goes back from a newer store to an older one
    """
    n_threads = len(prog)
    # State:
    # - done_masks: bitmask of executed instructions per thread
    # - views: per-thread dict (as sorted tuple) of addr -> (version, val) visible to thread t
    # - pending_props: tuple of (addr, version, val, target_thread) writes not yet propagated
    # - regs: sorted tuple of (reg, val)
    init_done = (0,) * n_threads
    init_views: Tuple[Tuple[Tuple[str, Tuple[int, int]], ...], ...] = ((),) * n_threads
    init_props: Tuple[Tuple[str, int, int, int], ...] = ()
    init_regs: Tuple[Tuple[str, int], ...] = ()

    visited: Set[object] = set()
    outcomes: Set[Tuple[Tuple[str, int], ...]] = set()
    stack = [(init_done, init_views, init_props, init_regs)]

    while stack:
        done, views, props, regs = stack.pop()
        state = (done, views, props, regs)
        if state in visited:
            continue
        visited.add(state)

        if all(done[t] == (1 << len(prog[t])) - 1 for t in range(n_threads)) and not props:
            outcomes.add(regs)
            continue

        # 1. Propagate any pending store to a single target thread (Non-MCA!)
        for idx, (addr, version, val, target) in enumerate(props):
            v_t = dict(views[target])
            if version > v_t.get(addr, (0, 0))[0]:
                v_t[addr] = (version, val)
            nxt_views = views[:target] + (tuple(sorted(v_t.items())),) + views[target + 1 :]
            nxt_props = props[:idx] + props[idx + 1 :]
            stack.append((done, nxt_views, nxt_props, regs))

        # 2. Issue any ready instruction on any thread (out-of-order across distinct addresses,
        #    blocked by earlier FENCE or same-address instruction)
        regs_d = dict(regs)
        for t in range(n_threads):
            insns = prog[t]
            mask = done[t]
            for i, inst in enumerate(insns):
                if mask & (1 << i):
                    continue
                # Check if any earlier unexecuted instruction blocks i
                blocked = False
                for j in range(i):
                    if not (mask & (1 << j)):
                        prev_inst = insns[j]
                        if prev_inst.op == "FENCE" or inst.op == "FENCE":
                            blocked = True
                            break
                        if prev_inst.addr == inst.addr:
                            blocked = True
                            break
                if blocked:
                    continue

                nxt_done = done[:t] + (mask | (1 << i),) + done[t + 1 :]
                if inst.op == "FENCE":
                    # DMB ensures all writes visible to thread t have propagated to all threads
                    # (here modeled as requiring all pending propagations to drain first)
                    if not props:
                        stack.append((nxt_done, views, props, regs))
                elif inst.op == "ST":
                    # Immediately visible to own thread t; asynchronously propagated to other threads
                    v_t = dict(views[t])
                    version = 1 + max(dict(v).get(inst.addr, (0, 0))[0] for v in views)
                    v_t[inst.addr] = (version, inst.val)
                    nxt_views = views[:t] + (tuple(sorted(v_t.items())),) + views[t + 1 :]
                    new_props = list(props)
                    for other in range(n_threads):
                        if other != t:
                            new_props.append((inst.addr, version, inst.val, other))
                    stack.append((nxt_done, nxt_views, tuple(sorted(new_props)), regs))
                elif inst.op == "LD":
                    v_t = dict(views[t])
                    r2 = dict(regs_d)
                    r2[inst.reg] = v_t.get(inst.addr, (0, 0))[1]
                    stack.append((nxt_done, views, props, tuple(sorted(r2.items()))))

    return outcomes, len(visited)


# ---------------------------------------------------------------------------
# 4 Canonical Litmus Tests
# ---------------------------------------------------------------------------

def litmus_sb(fenced: bool = False) -> Program:
    f = (Inst("FENCE"),) if fenced else ()
    return (
        (Inst("ST", "x", 1), *f, Inst("LD", "y", reg="r0")),
        (Inst("ST", "y", 1), *f, Inst("LD", "x", reg="r1")),
    )


def litmus_mp(fenced: bool = False) -> Program:
    f = (Inst("FENCE"),) if fenced else ()
    return (
        (Inst("ST", "data", 1), *f, Inst("ST", "flag", 1)),
        (Inst("LD", "flag", reg="r0"), *f, Inst("LD", "data", reg="r1")),
    )


def litmus_lb(fenced: bool = False) -> Program:
    f = (Inst("FENCE"),) if fenced else ()
    return (
        (Inst("LD", "x", reg="r0"), *f, Inst("ST", "y", 1)),
        (Inst("LD", "y", reg="r1"), *f, Inst("ST", "x", 1)),
    )


def litmus_iriw(fenced: bool = False) -> Program:
    f = (Inst("FENCE"),) if fenced else ()
    return (
        (Inst("ST", "x", 1),),
        (Inst("ST", "y", 1),),
        (Inst("LD", "x", reg="r0"), *f, Inst("LD", "y", reg="r1")),
        (Inst("LD", "y", reg="r2"), *f, Inst("LD", "x", reg="r3")),
    )


def has_outcome(outcomes: Set[Tuple[Tuple[str, int], ...]], target: Dict[str, int]) -> bool:
    key = tuple(sorted(target.items()))
    return key in outcomes


def run_benchmarks() -> Dict[str, object]:
    tests = [
        ("SB", litmus_sb(False), litmus_sb(True), {"r0": 0, "r1": 0}),
        ("MP", litmus_mp(False), litmus_mp(True), {"r0": 1, "r1": 0}),
        ("LB", litmus_lb(False), litmus_lb(True), {"r0": 1, "r1": 1}),
        ("IRIW", litmus_iriw(False), litmus_iriw(True), {"r0": 1, "r1": 0, "r2": 1, "r3": 0}),
    ]

    rows: List[Dict[str, object]] = []
    for name, unfenced, fenced, weak_target in tests:
        t0 = time.perf_counter()
        sc_out, sc_states = explore_sc(unfenced)
        tso_out, tso_states = explore_tso(unfenced)
        arm_out, arm_states = explore_arm_relaxed(unfenced)
        arm_f_out, arm_f_states = explore_arm_relaxed(fenced)
        ms = (time.perf_counter() - t0) * 1000.0

        rows.append(
            {
                "litmus": name,
                "sc_outcomes": len(sc_out),
                "tso_outcomes": len(tso_out),
                "arm_outcomes": len(arm_out),
                "arm_fenced_outcomes": len(arm_f_out),
                "weak_sc": has_outcome(sc_out, weak_target),
                "weak_tso": has_outcome(tso_out, weak_target),
                "weak_arm": has_outcome(arm_out, weak_target),
                "weak_arm_fenced": has_outcome(arm_f_out, weak_target),
                "sc_states": sc_states,
                "tso_states": tso_states,
                "arm_states": arm_states,
                "arm_fenced_states": arm_f_states,
                "ms": round(ms, 2),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="Reachable Litmus Outcomes: SC vs x86-TSO vs ARMv8 vs Fenced-ARM",
        subtitle="Relaxed models permit strictly more register outcomes; DMB fences restore SC",
        categories=[str(r["litmus"]) for r in rows],
        series=[
            ("SC", [float(r["sc_outcomes"]) for r in rows]),
            ("x86-TSO", [float(r["tso_outcomes"]) for r in rows]),
            ("ARMv8 Relaxed", [float(r["arm_outcomes"]) for r in rows]),
            ("ARMv8 + DMB", [float(r["arm_fenced_outcomes"]) for r in rows]),
        ],
        y_label="Distinct Final Outcomes",
        out_path=charts_dir / "memory_model_litmus_outcomes.svg",
    )

    bar_chart(
        title="State-Space Size Under Exhaustive Operational Exploration (ARMv8)",
        subtitle="Total distinct microarchitectural states explored per canonical litmus test",
        labels=[str(r["litmus"]) for r in rows],
        values=[float(r["arm_states"]) for r in rows],
        y_label="Explored States",
        out_path=charts_dir / "memory_model_fence_cost.svg",
    )

    return {"litmus_results": rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
