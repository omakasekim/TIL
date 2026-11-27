#!/usr/bin/env python3
"""Disaggregated Far-Memory Paging & Adaptive Majority-Stride Prefetching.

Implements from scratch using only Python's standard library:
1. Two-tier disaggregated memory hierarchy: local DRAM page cache (80 ns hit)
   backed by RDMA far-memory pool (3,500 ns demand 4KB read, 1,200 ns/page
   batched RDMA prefetch, 2,800 ns dirty eviction writeback).
2. Three paging/prefetching policies:
   - Demand LRU: standard 4KB demand paging with LRU eviction.
   - Majority-Stride Prefetcher (Leap-style): tracks recent page-fault address
     deltas in a sliding window, identifies the dominant stride via Boyer-Moore
     majority vote, and adapts prefetch window size dynamically on prefetch hits.
   - Adaptive Batch + Clean-First Eviction: combines majority-stride prefetching
     with clean-first eviction preference to keep dirty writebacks off the
     critical fault path.
3. Realistic workloads (Sequential Scan, Strided Scientific Stencil, Zipfian
   Pointer Chasing, and Hybrid Mixed) evaluated across local DRAM ratios.
"""

from __future__ import annotations

import json
import random
import sys
import time
from collections import OrderedDict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Deque, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart

LOCAL_DRAM_NS = 80.0
RDMA_DEMAND_READ_NS = 3500.0
RDMA_PREFETCH_PAGE_NS = 1200.0
RDMA_DIRTY_EVICT_NS = 2800.0


@dataclass
class AccessOp:
    page_id: int
    is_write: bool


@dataclass
class SimMetrics:
    policy: str
    workload: str
    local_ratio: float
    total_ops: int
    page_faults: int
    prefetch_issued: int
    prefetch_hits: int
    dirty_evictions: int
    avg_latency_ns: float
    p99_latency_ns: float
    fault_rate_pct: float
    prefetch_accuracy_pct: float


def boyer_moore_majority_stride(deltas: Sequence[int]) -> Optional[int]:
    """Identify a majority stride (> 50% of window) in O(W) time and O(1) space."""
    if not deltas:
        return None
    candidate: Optional[int] = None
    count = 0
    for d in deltas:
        if d == 0:
            continue
        if count == 0:
            candidate = d
            count = 1
        elif d == candidate:
            count += 1
        else:
            count -= 1
    if candidate is None:
        return None
    freq = sum(1 for d in deltas if d == candidate)
    return candidate if freq * 2 > len(deltas) else None


class FarMemoryManager:
    """Simulates local DRAM cache + RDMA far-memory paging & prefetching."""

    def __init__(self, local_capacity: int, policy: str) -> None:
        assert local_capacity >= 4
        assert policy in {"demand_lru", "leap_prefetch", "adaptive_clean"}
        self.capacity = local_capacity
        self.policy = policy
        # OrderedDict: page_id -> [is_dirty, is_prefetched_unused]
        self.dram: OrderedDict[int, List[bool]] = OrderedDict()
        self.fault_history: Deque[int] = deque(maxlen=16)
        self.last_tracked_page: Optional[int] = None
        self.prefetch_window = 1
        self.max_prefetch_window = min(16, max(4, local_capacity // 8))

        self.page_faults = 0
        self.prefetch_issued = 0
        self.prefetch_hits = 0
        self.dirty_evictions = 0

    def _evict_one(self) -> float:
        """Evict one page from local DRAM, returning writeback penalty (ns)."""
        if len(self.dram) < self.capacity:
            return 0.0
        if self.policy == "adaptive_clean":
            # Scan oldest 8 pages to prefer evicting a clean page off the critical path
            victim_pid: Optional[int] = None
            checked = 0
            for pid, flags in self.dram.items():
                if not flags[0]:
                    victim_pid = pid
                    break
                checked += 1
                if checked >= 8:
                    break
            if victim_pid is not None:
                self.dram.pop(victim_pid)
                return 0.0
        _, flags = self.dram.popitem(last=False)
        if flags[0]:
            self.dirty_evictions += 1
            return RDMA_DIRTY_EVICT_NS
        return 0.0

    def _insert_page(self, page_id: int, is_write: bool, is_prefetch: bool) -> float:
        penalty = 0.0
        if page_id in self.dram:
            self.dram.move_to_end(page_id)
            if is_write:
                self.dram[page_id][0] = True
            return 0.0
        if len(self.dram) >= self.capacity:
            penalty += self._evict_one()
        self.dram[page_id] = [is_write, is_prefetch]
        return penalty

    def access(self, op: AccessOp) -> float:
        pid = op.page_id
        if pid in self.dram:
            flags = self.dram[pid]
            if flags[1]:
                # Prefetched page was actually used (minor fault / access bit tracked by Leap)
                flags[1] = False
                self.prefetch_hits += 1
                if self.last_tracked_page is not None:
                    self.fault_history.append(pid - self.last_tracked_page)
                self.last_tracked_page = pid
                if self.policy in {"leap_prefetch", "adaptive_clean"}:
                    self.prefetch_window = min(self.max_prefetch_window, self.prefetch_window * 2)
            if op.is_write:
                flags[0] = True
            self.dram.move_to_end(pid)
            return LOCAL_DRAM_NS

        # Major page fault -> RDMA far-memory fetch
        self.page_faults += 1
        latency = LOCAL_DRAM_NS + RDMA_DEMAND_READ_NS
        latency += self._insert_page(pid, is_write=op.is_write, is_prefetch=False)

        if self.last_tracked_page is not None:
            self.fault_history.append(pid - self.last_tracked_page)
        self.last_tracked_page = pid

        if self.policy in {"leap_prefetch", "adaptive_clean"}:
            stride = boyer_moore_majority_stride(list(self.fault_history))
            if stride is not None:
                # Batch RDMA prefetch k pages ahead along detected majority stride
                k = self.prefetch_window
                batch_fetched = 0
                for step in range(1, k + 1):
                    target = pid + stride * step
                    if target >= 0 and target not in self.dram:
                        # Background eviction + batched RDMA transfer (partially hidden)
                        ev_pen = self._insert_page(target, is_write=False, is_prefetch=True)
                        # Batched RDMA overhead is amortized; only 25% sits on critical path
                        latency += 0.25 * RDMA_PREFETCH_PAGE_NS + 0.15 * ev_pen
                        self.prefetch_issued += 1
                        batch_fetched += 1
                if batch_fetched == 0:
                    self.prefetch_window = max(1, self.prefetch_window // 2)
            else:
                # No majority stride (random pointer chasing): shrink window to avoid thrashing
                self.prefetch_window = max(1, self.prefetch_window // 2)

        return latency


def generate_workload(kind: str, num_pages: int, total_ops: int, seed: int) -> List[AccessOp]:
    rng = random.Random(seed)
    ops: List[AccessOp] = []
    if kind == "sequential":
        for i in range(total_ops):
            ops.append(AccessOp(page_id=i % num_pages, is_write=(i % 5 == 0)))
    elif kind == "strided":
        stride = 3
        cur = 0
        for i in range(total_ops):
            ops.append(AccessOp(page_id=cur % num_pages, is_write=(i % 4 == 0)))
            cur = (cur + stride) % num_pages
    elif kind == "zipfian":
        # Hot working set (15% of pages get 70% of accesses) + cold tail
        hot = max(8, int(num_pages * 0.15))
        for i in range(total_ops):
            if rng.random() < 0.70:
                pid = rng.randrange(hot)
            else:
                pid = rng.randrange(num_pages)
            ops.append(AccessOp(page_id=pid, is_write=(rng.random() < 0.25)))
    elif kind == "hybrid":
        # Alternates strided tensor phases with random lookup bursts
        cur = 0
        for i in range(total_ops):
            phase = (i // 120) % 3
            if phase in (0, 1):
                cur = (cur + 2) % num_pages
                pid = cur
            else:
                pid = rng.randrange(num_pages)
            ops.append(AccessOp(page_id=pid, is_write=(i % 3 == 0)))
    else:
        raise ValueError(f"Unknown workload: {kind}")
    return ops


def evaluate_policy(
    workload: str,
    policy: str,
    num_pages: int,
    local_ratio: float,
    total_ops: int = 2400,
    seed: int = 2026,
) -> SimMetrics:
    cap = max(8, int(num_pages * local_ratio))
    ops = generate_workload(workload, num_pages, total_ops, seed)
    mgr = FarMemoryManager(local_capacity=cap, policy=policy)
    latencies = [mgr.access(op) for op in ops]
    latencies_sorted = sorted(latencies)
    p99 = latencies_sorted[int(0.99 * (len(latencies_sorted) - 1))]
    avg_ns = sum(latencies) / len(latencies)
    fault_rate = (mgr.page_faults / total_ops) * 100.0
    acc = (mgr.prefetch_hits / mgr.prefetch_issued * 100.0) if mgr.prefetch_issued else 0.0
    return SimMetrics(
        policy=policy,
        workload=workload,
        local_ratio=local_ratio,
        total_ops=total_ops,
        page_faults=mgr.page_faults,
        prefetch_issued=mgr.prefetch_issued,
        prefetch_hits=mgr.prefetch_hits,
        dirty_evictions=mgr.dirty_evictions,
        avg_latency_ns=round(avg_ns, 1),
        p99_latency_ns=round(p99, 1),
        fault_rate_pct=round(fault_rate, 2),
        prefetch_accuracy_pct=round(acc, 1),
    )


def run_benchmarks() -> Dict[str, object]:
    t0 = time.perf_counter()
    num_pages = 512
    ratios = [0.125, 0.25, 0.50, 0.75]
    policies = ["demand_lru", "leap_prefetch", "adaptive_clean"]

    ratio_rows: List[Dict[str, object]] = []
    for r in ratios:
        row: Dict[str, object] = {"local_ratio_pct": int(r * 100)}
        for pol in policies:
            m = evaluate_policy("hybrid", pol, num_pages=num_pages, local_ratio=r)
            row[pol] = {
                "avg_ns": m.avg_latency_ns,
                "fault_rate_pct": m.fault_rate_pct,
                "dirty_evictions": m.dirty_evictions,
                "prefetch_acc_pct": m.prefetch_accuracy_pct,
            }
        ratio_rows.append(row)

    workloads = ["sequential", "strided", "zipfian", "hybrid"]
    workload_rows: List[Dict[str, object]] = []
    for wl in workloads:
        m_lru = evaluate_policy(wl, "demand_lru", num_pages=num_pages, local_ratio=0.25)
        m_leap = evaluate_policy(wl, "leap_prefetch", num_pages=num_pages, local_ratio=0.25)
        m_adp = evaluate_policy(wl, "adaptive_clean", num_pages=num_pages, local_ratio=0.25)
        workload_rows.append(
            {
                "workload": wl,
                "demand_lru_faults": m_lru.page_faults,
                "leap_faults": m_leap.page_faults,
                "adaptive_faults": m_adp.page_faults,
                "demand_lru_ns": m_lru.avg_latency_ns,
                "adaptive_ns": m_adp.avg_latency_ns,
                "speedup": round(m_lru.avg_latency_ns / max(m_adp.avg_latency_ns, 1e-6), 2),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="Far-Memory Effective Access Latency vs. Local DRAM Ratio (Hybrid Workload)",
        subtitle="512-page working set over RDMA far memory (3.5 us demand fault vs. majority-stride prefetch)",
        x_labels=[f"{r['local_ratio_pct']}% DRAM" for r in ratio_rows],
        series=[
            ("Demand LRU", [float(r["demand_lru"]["avg_ns"]) for r in ratio_rows]),
            ("Leap Majority-Stride", [float(r["leap_prefetch"]["avg_ns"]) for r in ratio_rows]),
            ("Adaptive Clean-First", [float(r["adaptive_clean"]["avg_ns"]) for r in ratio_rows]),
        ],
        y_label="Avg Latency (ns)",
        out_path=charts_dir / "far_memory_latency.svg",
    )

    grouped_bar_chart(
        title="Major Page Faults Across Workloads at 25% Local DRAM",
        subtitle="Boyer-Moore majority-stride prefetching slashes faults on regular patterns without thrashing Zipfian",
        categories=[str(r["workload"]) for r in workload_rows],
        series=[
            ("Demand LRU", [float(r["demand_lru_faults"]) for r in workload_rows]),
            ("Leap Prefetch", [float(r["leap_faults"]) for r in workload_rows]),
            ("Adaptive Clean-First", [float(r["adaptive_faults"]) for r in workload_rows]),
        ],
        y_label="Major Page Faults",
        out_path=charts_dir / "prefetch_fault_reduction.svg",
    )

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return {
        "runtime_ms": round(elapsed_ms, 2),
        "ratio_sweep_hybrid": ratio_rows,
        "workload_comparison_25pct": workload_rows,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
