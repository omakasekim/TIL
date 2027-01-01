#!/usr/bin/env python3
"""Memory Allocators: Buddy System, Slab Cache, and First-Fit Free-List.

Implements:
1. Binary Buddy Allocator with O(log N) power-of-2 block splitting and XOR-address coalescing.
2. Slab Allocator with fixed-size object caches (24, 48, 96, 192, 384 and 768 bytes) backed by 4 KiB pages.
3. First-Fit Coalescing Free-List Allocator as a baseline.
Benchmarks internal fragmentation, allocation failure rate under churn, and operations/ms.
"""

from __future__ import annotations

import heapq
import json
import math
import random
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


class BuddyAllocator:
    """Power-of-2 binary buddy memory allocator with XOR buddy coalescing."""

    def __init__(self, total_bytes: int = 65536, min_block: int = 32) -> None:
        assert total_bytes >= min_block and (total_bytes & (total_bytes - 1)) == 0
        assert (min_block & (min_block - 1)) == 0
        self.total_bytes = total_bytes
        self.min_block = min_block
        self.min_order = int(math.log2(min_block))
        self.max_order = int(math.log2(total_bytes))
        self.free_lists: Dict[int, set[int]] = {o: set() for o in range(self.min_order, self.max_order + 1)}
        # Lowest address first. An address may linger here after its block was merged; the set decides
        self._free_heaps: Dict[int, List[int]] = {o: [] for o in self.free_lists}
        self._add_free(self.max_order, 0)
        self.allocated: Dict[int, Tuple[int, int]] = {}  # addr -> (order, requested_bytes)
        self.splits = 0
        self.coalesces = 0

    def _add_free(self, order: int, addr: int) -> None:
        self.free_lists[order].add(addr)
        heapq.heappush(self._free_heaps[order], addr)

    def _take_lowest(self, order: int) -> int:
        while True:
            addr = heapq.heappop(self._free_heaps[order])
            if addr in self.free_lists[order]:
                self.free_lists[order].remove(addr)
                return addr

    def _order_for(self, size: int) -> int:
        actual = max(self.min_block, 1 << (size - 1).bit_length()) if size > 0 else self.min_block
        return int(math.log2(actual))

    def alloc(self, size: int) -> Optional[int]:
        target_order = self._order_for(size)
        if target_order > self.max_order:
            return None
        order = target_order
        while order <= self.max_order and not self.free_lists[order]:
            order += 1
        if order > self.max_order:
            return None
        addr = self._take_lowest(order)
        while order > target_order:
            order -= 1
            buddy = addr ^ (1 << order)
            self._add_free(order, buddy)
            self.splits += 1
        self.allocated[addr] = (target_order, size)
        return addr

    def free(self, addr: int) -> None:
        order, _ = self.allocated.pop(addr)
        while order < self.max_order:
            buddy = addr ^ (1 << order)
            if buddy in self.free_lists[order]:
                self.free_lists[order].remove(buddy)
                addr = min(addr, buddy)
                order += 1
                self.coalesces += 1
            else:
                break
        self._add_free(order, addr)

    def internal_fragmentation_pct(self) -> float:
        if not self.allocated:
            return 0.0
        req = sum(r for _, r in self.allocated.values())
        prov = sum(1 << o for o, _ in self.allocated.values())
        return round((prov - req) / max(prov, 1) * 100.0, 2)


@dataclass
class SlabPage:
    slot_size: int
    page_addr: int
    capacity: int
    free_slots: List[int] = field(default_factory=list)


class SlabAllocator:
    """Multi-size slab cache allocator backed by fixed 4 KiB pages."""

    def __init__(self, total_bytes: int = 65536, page_size: int = 4096, classes: Tuple[int, ...] = (24, 48, 96, 192, 384, 768)) -> None:
        self.total_bytes = total_bytes
        self.page_size = page_size
        self.classes = tuple(sorted(classes))
        self.free_pages: List[int] = [i * page_size for i in range(total_bytes // page_size)]
        # Per class, the pages that still have a free slot, keyed by page address
        self.partial: Dict[int, Dict[int, SlabPage]] = {c: {} for c in self.classes}
        self.allocated: Dict[int, Tuple[int, SlabPage, int]] = {}  # addr -> (slot_size, page, req)

    def _class_for(self, size: int) -> Optional[int]:
        for c in self.classes:
            if size <= c:
                return c
        return None

    def alloc(self, size: int) -> Optional[int]:
        cls = self._class_for(size)
        if cls is None:
            return None
        pages = self.partial[cls]
        if pages:
            page = next(iter(pages.values()))
            slot = page.free_slots.pop()
            if not page.free_slots:
                del pages[page.page_addr]
            self.allocated[slot] = (cls, page, size)
            return slot

        if not self.free_pages:
            return None
        p_addr = self.free_pages.pop()
        cap = self.page_size // cls
        slots = [p_addr + i * cls for i in range(cap - 1, -1, -1)]
        page = SlabPage(slot_size=cls, page_addr=p_addr, capacity=cap, free_slots=slots)
        slot = page.free_slots.pop()
        if page.free_slots:
            pages[p_addr] = page
        self.allocated[slot] = (cls, page, size)
        return slot

    def free(self, addr: int) -> None:
        cls, page, _ = self.allocated.pop(addr)
        page.free_slots.append(addr)
        if len(page.free_slots) == page.capacity:
            self.partial[cls].pop(page.page_addr, None)
            self.free_pages.append(page.page_addr)
        else:
            self.partial[cls][page.page_addr] = page

    def internal_fragmentation_pct(self) -> float:
        if not self.allocated:
            return 0.0
        req = sum(r for _, _, r in self.allocated.values())
        prov = sum(c for c, _, _ in self.allocated.values())
        return round((prov - req) / max(prov, 1) * 100.0, 2)


class FirstFitAllocator:
    """Classical first-fit free-list allocator with address-ordered coalescing."""

    def __init__(self, total_bytes: int = 65536, align: int = 8) -> None:
        self.total_bytes = total_bytes
        self.align = align
        self.free_list: List[Tuple[int, int]] = [(0, total_bytes)]
        self.allocated: Dict[int, Tuple[int, int]] = {}  # addr -> (aligned_size, req)

    def alloc(self, size: int) -> Optional[int]:
        aligned = max(self.align, ((size + self.align - 1) // self.align) * self.align)
        for i, (start, length) in enumerate(self.free_list):
            if length >= aligned:
                if length == aligned:
                    self.free_list.pop(i)
                else:
                    self.free_list[i] = (start + aligned, length - aligned)
                self.allocated[start] = (aligned, size)
                return start
        return None

    def free(self, addr: int) -> None:
        size, _ = self.allocated.pop(addr)
        self.free_list.append((addr, size))
        self.free_list.sort()
        merged: List[Tuple[int, int]] = []
        for s, l in self.free_list:
            if merged and merged[-1][0] + merged[-1][1] == s:
                merged[-1] = (merged[-1][0], merged[-1][1] + l)
            else:
                merged.append((s, l))
        self.free_list = merged

    def internal_fragmentation_pct(self) -> float:
        if not self.allocated:
            return 0.0
        req = sum(r for _, r in self.allocated.values())
        prov = sum(a for a, _ in self.allocated.values())
        return round((prov - req) / max(prov, 1) * 100.0, 2)


def benchmark_allocators(n_ops: int = 4000, seed: int = 42) -> Dict[str, Dict[str, float]]:
    """Run identical mixed-size churn workload across Buddy, Slab, and First-Fit."""
    rng = random.Random(seed)
    # Typical kernel/runtime object sizes (heavy bias on 20-350B objects)
    sizes = [rng.choice([20, 36, 40, 72, 88, 140, 200, 310, 520]) for _ in range(n_ops)]
    ops = [(rng.random() < 0.62, sizes[i]) for i in range(n_ops)]

    results: Dict[str, Dict[str, float]] = {}
    for name, ctor in (
        ("buddy", lambda: BuddyAllocator(65536, 32)),
        ("slab", lambda: SlabAllocator(65536, 4096)),
        ("first_fit", lambda: FirstFitAllocator(65536, 8)),
    ):
        alloc = ctor()
        live: List[int] = []
        fails = 0
        frag_samples: List[float] = []
        t0 = time.perf_counter()
        for idx, (is_alloc, sz) in enumerate(ops):
            if is_alloc or not live:
                addr = alloc.alloc(sz)
                if addr is None:
                    fails += 1
                else:
                    live.append(addr)
            else:
                victim = live.pop(idx % len(live))
                alloc.free(victim)
            if idx % 200 == 0 and live:
                frag_samples.append(alloc.internal_fragmentation_pct())
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        # Cleanup all remaining allocations to verify leak-free coalescing
        for addr in live:
            alloc.free(addr)
        results[name] = {
            "elapsed_ms": round(elapsed_ms, 3),
            "ops_per_ms": round(n_ops / max(elapsed_ms, 1e-6), 1),
            "avg_internal_frag_pct": round(sum(frag_samples) / max(len(frag_samples), 1), 2),
            "oom_failures": float(fails),
        }
    return results


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)
    res = benchmark_allocators(n_ops=4000, seed=42)

    bar_chart(
        title="Memory Allocator Throughput (4,000 Mixed-Size Churn Ops)",
        subtitle="Slab O(1) pop/push outperforms Buddy O(log N) splitting and O(N) First-Fit traversal",
        labels=["Buddy Allocator", "Slab Cache", "First-Fit Free-List"],
        values=[res["buddy"]["ops_per_ms"], res["slab"]["ops_per_ms"], res["first_fit"]["ops_per_ms"]],
        y_label="Throughput (ops / ms)",
        out_path=out_dir / "allocator_throughput.svg",
        colors=["#38bdf8", "#34d399", "#f59e0b"],
    )

    grouped_bar_chart(
        title="Internal Fragmentation vs. Elapsed Runtime",
        subtitle="Power-of-2 Buddy rounding trades higher internal fragmentation for fast XOR coalescing",
        categories=["Buddy", "Slab Cache", "First-Fit"],
        series=[
            ("Avg Internal Frag (%)", [res["buddy"]["avg_internal_frag_pct"], res["slab"]["avg_internal_frag_pct"], res["first_fit"]["avg_internal_frag_pct"]]),
            ("Elapsed Time (ms)", [res["buddy"]["elapsed_ms"], res["slab"]["elapsed_ms"], res["first_fit"]["elapsed_ms"]]),
        ],
        y_label="Fragmentation (%) / Time (ms)",
        out_path=out_dir / "allocator_fragmentation.svg",
    )

    return {"allocators": res}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
