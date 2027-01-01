#!/usr/bin/env python3
"""Graduate Module 01: Virtual Memory, Multi-Gen LRU (MGLRU) & Transparent Huge Pages (THP).

Implements and benchmarks two graduate-level OS memory management mechanisms:
1. 4-Level x86_64 Radix Page Table Walk (PML4 -> PDPT -> PD -> PT) vs. 2 MiB THP
   (stops at PD, reducing page-walk memory references by 25% and boosting TLB reach 512x).
2. Page Replacement under Scan-Heavy + Hot-Working-Set workloads:
   FIFO vs. LRU vs. Multi-Generational LRU (MGLRU-style 4-generation aging) proving
   scan resistance when sequential scans flood the page cache.
"""

from __future__ import annotations

import json
import random
import sys
from collections import OrderedDict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Deque, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


# ---------------------------------------------------------------------------
# 1. 4-Level Radix Page Table & THP TLB-Reach Simulator
# ---------------------------------------------------------------------------

def split_va_4level(va: int) -> Tuple[int, int, int, int, int]:
    """Decode canonical 48-bit virtual address into (PML4, PDPT, PD, PT, offset)."""
    offset = va & 0xFFF
    pt = (va >> 12) & 0x1FF
    pd = (va >> 21) & 0x1FF
    pdpt = (va >> 30) & 0x1FF
    pml4 = (va >> 39) & 0x1FF
    return pml4, pdpt, pd, pt, offset


def simulate_tlb_reach(working_set_mb: int, tlb_entries: int = 64, use_thp_2mb: bool = False, accesses: int = 20_000, seed: int = 7) -> Dict[str, float]:
    rng = random.Random(seed)
    page_shift = 21 if use_thp_2mb else 12  # 2 MiB vs 4 KiB
    num_pages = max(1, (working_set_mb * 1024 * 1024) >> page_shift)
    tlb: OrderedDict[int, int] = OrderedDict()
    hits = 0
    misses = 0
    walk_mem_refs = 0
    levels = 3 if use_thp_2mb else 4

    for _ in range(accesses):
        vpn = rng.randrange(num_pages)
        if vpn in tlb:
            hits += 1
            tlb.move_to_end(vpn)
        else:
            misses += 1
            walk_mem_refs += levels
            if len(tlb) >= tlb_entries:
                tlb.popitem(last=False)
            tlb[vpn] = vpn

    return {
        "page_size": "2MiB_THP" if use_thp_2mb else "4KiB",
        "tlb_hit_rate_pct": round(hits / accesses * 100.0, 2),
        "tlb_misses": float(misses),
        "page_walk_mem_refs": float(walk_mem_refs),
    }


# ---------------------------------------------------------------------------
# 2. Page Reclaim: FIFO vs. Classic LRU vs. Multi-Generational LRU (MGLRU)
# ---------------------------------------------------------------------------

def generate_scan_plus_hot_trace(hot_pages: int = 60, scan_pages: int = 600, length: int = 6000, seed: int = 42) -> List[int]:
    """Mixed trace: hot working set (Zipf-like) punctuated by sequential streaming scans."""
    rng = random.Random(seed)
    trace: List[int] = []
    scan_cursor = 10_000
    for i in range(length):
        if (i % 200) < 40:
            trace.append(scan_cursor)
            scan_cursor += 1
            if scan_cursor >= 10_000 + scan_pages:
                scan_cursor = 10_000
        else:
            trace.append(rng.randrange(hot_pages))
    return trace


def sim_fifo(trace: List[int], capacity: int) -> float:
    cache: OrderedDict[int, None] = OrderedDict()
    hits = 0
    for p in trace:
        if p in cache:
            hits += 1
        else:
            if len(cache) >= capacity:
                cache.popitem(last=False)
            cache[p] = None
    return round(hits / len(trace) * 100.0, 2)


def sim_lru(trace: List[int], capacity: int) -> float:
    cache: OrderedDict[int, None] = OrderedDict()
    hits = 0
    for p in trace:
        if p in cache:
            hits += 1
            cache.move_to_end(p)
        else:
            if len(cache) >= capacity:
                cache.popitem(last=False)
            cache[p] = None
    return round(hits / len(trace) * 100.0, 2)


def sim_mglru(trace: List[int], capacity: int, num_gens: int = 4) -> float:
    """Simplified Multi-Generational LRU: evicts from the oldest generation, single-use pages first."""
    if num_gens < 2:
        raise ValueError("num_gens must be at least 2")
    # gens[0] is the oldest generation, gens[-1] the youngest; each maps page -> refs (0 = single-use tier)
    gens: Deque[OrderedDict[int, int]] = deque(OrderedDict() for _ in range(num_gens))
    loc: Dict[int, OrderedDict[int, int]] = {}
    hits = 0

    for p in trace:
        if p in loc:
            hits += 1
            refs = loc[p].pop(p)
            gens[-1][p] = min(refs + 1, 3)  # promote to youngest generation
            loc[p] = gens[-1]
            continue
        if len(loc) >= capacity:
            while True:
                while not gens[0]:
                    # Aging: the oldest generation is used up, so open a new youngest one
                    gens.popleft()
                    gens.append(OrderedDict())
                victim = next((k for k, r in gens[0].items() if r == 0), None)
                if victim is not None:
                    break
                # Only multi-use pages left: one more generation to live, one reference less
                for k, r in gens[0].items():
                    gens[1][k] = r - 1
                    loc[k] = gens[1]
                gens[0].clear()
            del gens[0][victim]
            del loc[victim]
        # New pages skip the youngest generations, so 1-hit scans reach the oldest one fast
        gens[1][p] = 0
        loc[p] = gens[1]
    return round(hits / len(trace) * 100.0, 2)


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    ws_sizes = [1, 8, 32, 128]
    hits_4k, hits_2m = [], []
    tlb_table = {}
    for ws in ws_sizes:
        r4 = simulate_tlb_reach(ws, tlb_entries=64, use_thp_2mb=False)
        r2 = simulate_tlb_reach(ws, tlb_entries=64, use_thp_2mb=True)
        hits_4k.append(r4["tlb_hit_rate_pct"])
        hits_2m.append(r2["tlb_hit_rate_pct"])
        tlb_table[f"{ws}MB"] = {"4KiB": r4, "2MiB_THP": r2}

    grouped_bar_chart(
        title="TLB Reach & Hit Rate: 4 KiB Base Pages vs. 2 MiB Transparent Huge Pages",
        subtitle="64-entry dTLB across 1 MB to 128 MB random working sets (512x TLB reach expansion)",
        categories=[f"{w} MiB" for w in ws_sizes],
        series=[("4 KiB Pages (%)", hits_4k), ("2 MiB THP (%)", hits_2m)],
        y_label="TLB Hit Rate (%)",
        out_path=out_dir / "thp_tlb_reach.svg",
    )

    trace = generate_scan_plus_hot_trace(hot_pages=60, scan_pages=600, length=6000)
    r_fifo = sim_fifo(trace, capacity=80)
    r_lru = sim_lru(trace, capacity=80)
    r_mglru = sim_mglru(trace, capacity=80)

    bar_chart(
        title="Scan-Resistant Page Cache Hit Rate: FIFO vs. LRU vs. MGLRU",
        subtitle="60-page hot working set under periodic sequential scans (cache capacity = 80 pages)",
        labels=["FIFO", "Classic LRU", "MGLRU (4-Gen)"],
        values=[r_fifo, r_lru, r_mglru],
        y_label="Cache Hit Rate (%)",
        out_path=out_dir / "mglru_scan_resistance.svg",
        colors=["#f43f5e", "#f59e0b", "#34d399"],
    )

    return {
        "tlb_reach": tlb_table,
        "page_reclaim_hit_rate_pct": {"fifo": r_fifo, "lru": r_lru, "mglru": r_mglru},
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
