#!/usr/bin/env python3
"""Master's Year 2: Hardware Virtualization — EPT 2D Nested Paging, PWC & Huge Pages.

Implements a 2D page-table walker that counts memory accesses for x86-64 hardware-assisted
virtualization (Guest 4-level page table nested inside 4-level Extended Page
Tables / EPT):
1. Naive 2D Nested Page Walk: up to (Lg + 1) * (Lh + 1) - 1 = 24 memory
   accesses per TLB miss.
2. EPT Page-Walk Cache (PWC): caches upper EPT translation levels (PML4, PDPT,
   PD) to collapse repeated host walks during a guest page walk.
3. VPID-Tagged TLB + 2 MiB Huge Pages: eliminates redundant guest/host levels
   and avoids TLB flushes across VM-exits.
"""

from __future__ import annotations

import json
import random
import sys
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


@dataclass
class WalkStats:
    tlb_hits: int = 0
    tlb_misses: int = 0
    total_mem_accesses: int = 0
    pwc_hits: int = 0
    pwc_misses: int = 0

    @property
    def avg_accesses_per_lookup(self) -> float:
        total = self.tlb_hits + self.tlb_misses
        return self.total_mem_accesses / max(total, 1)


class LRUCache:
    """Fixed-capacity LRU cache modeling TLB and Page-Walk Cache entries."""

    def __init__(self, capacity: int) -> None:
        self.capacity = capacity
        self._store: OrderedDict[Tuple[int, ...], int] = OrderedDict()

    def get(self, key: Tuple[int, ...]) -> int | None:
        if key not in self._store:
            return None
        self._store.move_to_end(key)
        return self._store[key]

    def put(self, key: Tuple[int, ...], value: int) -> None:
        if self.capacity <= 0:
            return
        if key in self._store:
            self._store.move_to_end(key)
        self._store[key] = value
        if len(self._store) > self.capacity:
            self._store.popitem(last=False)


class NestedMMUSimulator:
    """Simulates 2D nested page walks (gVA -> gPA -> hPA) with optional PWC & huge pages."""

    def __init__(
        self,
        tlb_entries: int = 64,
        use_pwc: bool = False,
        pwc_entries: int = 32,
        huge_pages: bool = False,
        guest_levels: int = 4,
        ept_levels: int = 4,
    ) -> None:
        self.tlb = LRUCache(tlb_entries)
        self.use_pwc = use_pwc
        self.pwc = LRUCache(pwc_entries) if use_pwc else LRUCache(0)
        self.huge_pages = huge_pages
        self.guest_levels = guest_levels - 1 if huge_pages else guest_levels
        self.ept_levels = ept_levels - 1 if huge_pages else ept_levels
        # EPT leaf entries map 4 KiB (bits 0-11) or 2 MiB (bits 0-20)
        self.page_shift = 21 if huge_pages else 12
        self.stats = WalkStats()

    def _ept_walk(self, gpa: int) -> int:
        """Translate a single Guest Physical Address (gPA) through EPT levels."""
        accesses = 0
        # Walk from top level (level=ept_levels) down to leaf (level=1)
        # Upper levels (level >= 2) can hit in the EPT Page-Walk Cache (PWC).
        start_level = self.ept_levels
        if self.use_pwc:
            for lvl in range(2, self.ept_levels + 1):
                prefix = gpa >> (self.page_shift + 9 * (lvl - 1))
                key = (lvl, prefix)
                if self.pwc.get(key) is not None:
                    self.stats.pwc_hits += 1
                    start_level = lvl - 1
                    break
            else:
                self.stats.pwc_misses += 1

        for lvl in range(start_level, 0, -1):
            accesses += 1
            if self.use_pwc and lvl >= 2:
                prefix = gpa >> (self.page_shift + 9 * (lvl - 1))
                self.pwc.put((lvl, prefix), gpa ^ (lvl * 0x9E3779B9))
        return accesses

    def translate(self, gva: int, vpid: int = 1) -> Tuple[int, int]:
        """Translate gVA -> hPA, returning (hPA, memory_accesses_incurred)."""
        vpn = gva >> self.page_shift
        offset = gva & ((1 << self.page_shift) - 1)
        cached = self.tlb.get((vpid, vpn))
        if cached is not None:
            self.stats.tlb_hits += 1
            return cached | offset, 0

        self.stats.tlb_misses += 1
        accesses = 0
        # Each guest page table level requires an EPT walk to locate the guest PTE in hPA,
        # followed by 1 memory read of the guest PTE itself.
        for g_lvl in range(self.guest_levels, 0, -1):
            # One 4 KiB guest table holds the entries of 512 consecutive pages
            guest_pt_gpa = ((vpn >> (9 * g_lvl)) << 12) + (g_lvl * 0x100000)
            accesses += self._ept_walk(guest_pt_gpa)
            accesses += 1  # Read guest page-table entry

        # Final EPT walk to translate the leaf gPA -> hPA
        final_gpa = (vpn << self.page_shift) + 0x40000000
        accesses += self._ept_walk(final_gpa)

        hpa = final_gpa + 0x80000000
        self.tlb.put((vpid, vpn), hpa)
        self.stats.total_mem_accesses += accesses
        return hpa | offset, accesses


def generate_trace(num_pages: int, num_accesses: int, seed: int = 42) -> List[int]:
    """Generate a deterministic 80/20 locality-skewed virtual address trace."""
    rng = random.Random(seed)
    hot_pages = max(1, num_pages // 5)
    trace: List[int] = []
    for _ in range(num_accesses):
        if rng.random() < 0.80:
            page = rng.randrange(hot_pages)
        else:
            page = rng.randrange(num_pages)
        offset = rng.randrange(4096)
        trace.append((page << 12) | offset)
    return trace


def run_single_miss_worst_case() -> Dict[str, int]:
    """Measure cold-miss 2D page-walk memory accesses for each hardware configuration."""
    gva = 0x00007F23_4567_8000
    configs = {
        "Naive 2D (4K)": NestedMMUSimulator(tlb_entries=0, use_pwc=False, huge_pages=False),
        "EPT + PWC (4K)": NestedMMUSimulator(tlb_entries=0, use_pwc=True, huge_pages=False),
        "2 MiB Huge Pages": NestedMMUSimulator(tlb_entries=0, use_pwc=False, huge_pages=True),
        "PWC + 2 MiB Huge": NestedMMUSimulator(tlb_entries=0, use_pwc=True, huge_pages=True),
    }
    results: Dict[str, int] = {}
    for name, sim in configs.items():
        # Warm PWC with one nearby address for PWC modes to show steady-state miss cost
        if sim.use_pwc:
            sim.translate(gva + 0x1000)
        _, accesses = sim.translate(gva)
        results[name] = accesses
    return results


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    cold_miss = run_single_miss_worst_case()
    working_sets = [32, 128, 512, 2048, 8192]
    naive_avg: List[float] = []
    pwc_avg: List[float] = []
    huge_pwc_avg: List[float] = []
    ws_table: Dict[str, Dict[str, float]] = {}

    for ws in working_sets:
        trace = generate_trace(num_pages=ws, num_accesses=4000, seed=42 + ws)
        s_naive = NestedMMUSimulator(tlb_entries=64, use_pwc=False, huge_pages=False)
        s_pwc = NestedMMUSimulator(tlb_entries=64, use_pwc=True, pwc_entries=32, huge_pages=False)
        s_huge = NestedMMUSimulator(tlb_entries=64, use_pwc=True, pwc_entries=32, huge_pages=True)
        for addr in trace:
            s_naive.translate(addr)
            s_pwc.translate(addr)
            s_huge.translate(addr)

        n_a = round(s_naive.stats.avg_accesses_per_lookup, 2)
        p_a = round(s_pwc.stats.avg_accesses_per_lookup, 2)
        h_a = round(s_huge.stats.avg_accesses_per_lookup, 2)
        naive_avg.append(n_a)
        pwc_avg.append(p_a)
        huge_pwc_avg.append(h_a)
        ws_table[f"{ws}_pages"] = {
            "naive_avg_mem_accesses": n_a,
            "pwc_avg_mem_accesses": p_a,
            "huge_pwc_avg_mem_accesses": h_a,
            "naive_tlb_hit_pct": round(s_naive.stats.tlb_hits / len(trace) * 100.0, 2),
            "huge_tlb_hit_pct": round(s_huge.stats.tlb_hits / len(trace) * 100.0, 2),
        }

    grouped_bar_chart(
        title="2D Nested Page-Walk Cost per TLB Miss (gVA -> gPA -> hPA)",
        subtitle="4-level Guest PT x 4-level EPT worst-case 24 memory reads reduced via PWC & 2 MiB Huge Pages",
        categories=list(cold_miss.keys()),
        series=[("Memory Accesses / Miss", [float(v) for v in cold_miss.values()])],
        y_label="Memory Accesses",
        out_path=out_dir / "nested_walk_accesses.svg",
    )

    line_chart(
        title="Average Page-Walk Memory Accesses vs. Working Set Size",
        subtitle="4,000-access 80/20 locality trace with 64-entry TLB across 32..8,192 4 KiB pages",
        x_labels=[f"{ws}p" for ws in working_sets],
        series=[
            ("Naive 2D Walk (4K)", naive_avg),
            ("EPT + PWC (4K)", pwc_avg),
            ("EPT + PWC + 2MiB Huge", huge_pwc_avg),
        ],
        y_label="Avg Mem Accesses / Lookup",
        out_path=out_dir / "working_set_walk_latency.svg",
    )

    return {"miss_accesses": cold_miss, "working_set_scaling": ws_table}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
