#!/usr/bin/env python3
"""Graduate Module 06: Parallel & Lock-Free Concurrency — ABA, Epoch Reclamation & MESI False Sharing.

Implements:
1. Lock-Free Treiber Stack demonstrating the classic ABA corruption bug on
   untagged CAS vs. 100% prevention via Monotonic Version-Tagged CAS +
   Epoch-Based Reclamation (EBR) safe deferred node freeing.
2. MESI Cache-Coherence Protocol Simulator quantifying invalidation storms
   from False Sharing (packed 8-byte counters sharing a 64-byte cache line)
   vs. 64-byte cache-line padding across 2 to 16 cores.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


# ---------------------------------------------------------------------------
# 1. ABA Problem vs. Tagged-Pointer CAS + Epoch-Based Reclamation (EBR)
# ---------------------------------------------------------------------------

@dataclass
class StackNode:
    addr: int
    val: str
    next_addr: Optional[int]


class AbaStackSim:
    """Deterministic interleaving proving untagged CAS falls to ABA while tagged+EBR rejects it."""

    def __init__(self, use_tagged_cas: bool) -> None:
        self.use_tagged_cas = use_tagged_cas
        self.mem: Dict[int, StackNode] = {
            100: StackNode(100, "A", 200),
            200: StackNode(200, "B", None),
        }
        self.head: Tuple[Optional[int], int] = (100, 0)  # (addr, version_tag)
        self.global_epoch = 0
        self.retired: List[Tuple[int, int]] = []  # (retire_epoch, addr)
        self.thread_epochs: Dict[str, Optional[int]] = {"T1": None, "T2": None}

    def enter_epoch(self, tid: str) -> None:
        self.thread_epochs[tid] = self.global_epoch

    def exit_epoch(self, tid: str) -> None:
        self.thread_epochs[tid] = None

    def retire(self, addr: int) -> None:
        self.retired.append((self.global_epoch, addr))

    def try_reclaim(self) -> List[int]:
        active = [e for e in self.thread_epochs.values() if e is not None]
        min_active = min(active) if active else self.global_epoch + 1
        freed = [a for ep, a in self.retired if ep < min_active]
        self.retired = [(ep, a) for ep, a in self.retired if ep >= min_active]
        return freed

    def cas_head(self, expected: Tuple[Optional[int], int], new_addr: Optional[int]) -> bool:
        if self.use_tagged_cas:
            if self.head != expected:
                return False
            self.head = (new_addr, self.head[1] + 1)
            return True
        if self.head[0] != expected[0]:
            return False
        self.head = (new_addr, self.head[1])
        return True


def run_aba_scenario(use_tagged_cas: bool) -> Dict[str, object]:
    s = AbaStackSim(use_tagged_cas=use_tagged_cas)
    # T1 starts pop(): reads head=100(A), next=200(B), then gets preempted
    s.enter_epoch("T1")
    t1_expected = s.head
    t1_next = s.mem[100].next_addr  # 200

    # T2 pops A(100), pops B(200), reuses freed address 100 for A' -> next=None
    s.enter_epoch("T2")
    assert s.cas_head(s.head, 200)  # pop A
    assert s.cas_head(s.head, None)  # pop B
    s.retire(200)
    s.mem[100] = StackNode(100, "A_reused", None)
    assert s.cas_head(s.head, 100)  # push A' at same addr 100
    s.exit_epoch("T2")

    # T1 resumes CAS(head, expected=100, new=200)
    t1_cas_ok = s.cas_head(t1_expected, t1_next)
    # If untagged, T1 succeeds and corrupts head to freed node 200!
    corrupted = t1_cas_ok and (s.head[0] == 200)
    freed_while_t1_active = s.try_reclaim()
    s.exit_epoch("T1")
    s.global_epoch += 1
    freed_after_t1_exit = s.try_reclaim()
    return {
        "tagged_cas": use_tagged_cas,
        "t1_stale_cas_succeeded": t1_cas_ok,
        "aba_corruption_detected": corrupted,
        "ebr_freed_while_pinned": len(freed_while_t1_active),
        "ebr_freed_after_unpin": len(freed_after_t1_exit),
    }


# ---------------------------------------------------------------------------
# 2. MESI Cache Coherence: False Sharing vs. 64-Byte Cache-Line Padding
# ---------------------------------------------------------------------------

def simulate_mesi_false_sharing(num_cores: int, writes_per_core: int, padded: bool) -> Dict[str, float]:
    """Simulate MESI Read-For-Ownership (RFO) invalidations across `num_cores`."""
    stride = 64 if padded else 8  # 64B cache line
    # line_addr -> (owner_core_or_None, state)
    owner: Dict[int, int] = {}
    invalidations = 0
    hits_modified = 0

    for step in range(writes_per_core):
        for core in range(num_cores):
            addr = core * stride
            line = addr // 64
            prev = owner.get(line)
            if prev is None:
                owner[line] = core
            elif prev == core:
                hits_modified += 1
            else:
                invalidations += 1
                owner[line] = core

    total_writes = num_cores * writes_per_core
    return {
        "cores": float(num_cores),
        "padded": padded,
        "rfo_invalidations": float(invalidations),
        "m_state_hits": float(hits_modified),
        "invalidation_rate_pct": round(invalidations / total_writes * 100.0, 2),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    aba_untagged = run_aba_scenario(use_tagged_cas=False)
    aba_tagged = run_aba_scenario(use_tagged_cas=True)

    core_counts = [2, 4, 8, 16]
    inv_unpadded, inv_padded = [], []
    mesi_table = {}
    for c in core_counts:
        u = simulate_mesi_false_sharing(c, writes_per_core=500, padded=False)
        p = simulate_mesi_false_sharing(c, writes_per_core=500, padded=True)
        inv_unpadded.append(u["rfo_invalidations"])
        inv_padded.append(p["rfo_invalidations"])
        mesi_table[f"{c}_cores"] = {"unpadded": u, "padded": p}

    grouped_bar_chart(
        title="MESI Cache-Line RFO Invalidations: False Sharing vs. 64-Byte Padding",
        subtitle="500 writes/core: packed 8B counters trigger 100% coherence traffic; 64B alignment yields 0 invalidations",
        categories=[f"{c} Cores" for c in core_counts],
        series=[("Unpadded (False Sharing)", inv_unpadded), ("64B Cache-Line Padded", inv_padded)],
        y_label="MESI RFO Invalidations",
        out_path=out_dir / "mesi_false_sharing.svg",
    )

    bar_chart(
        title="ABA Corruption & Epoch-Based Reclamation Safety Verification",
        subtitle="Untagged CAS corrupts stack head to freed node; Tagged CAS + EBR prevents ABA & premature free",
        labels=["Untagged CAS (Corrupt)", "Tagged CAS + EBR (Safe)"],
        values=[1.0 if aba_untagged["aba_corruption_detected"] else 0.0, 1.0 if aba_tagged["aba_corruption_detected"] else 0.0],
        y_label="ABA Corruption (1=Corrupt, 0=Safe)",
        out_path=out_dir / "aba_ebr_safety.svg",
        colors=["#f43f5e", "#34d399"],
    )

    return {"aba_untagged": aba_untagged, "aba_tagged": aba_tagged, "mesi": mesi_table}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
