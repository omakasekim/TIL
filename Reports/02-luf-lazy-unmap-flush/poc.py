#!/usr/bin/env python3
"""PoC: LUF (Lazy Unmap Flush) for Tiered DRAM + CXL Memory Systems.

Simulates a multi-CPU virtual memory subsystem under heavy page reclaim and
DRAM <-> CXL page migration, comparing:
1. Vanilla Linux (eager TLB shootdown IPI on every page unmap).
2. LUF Approach 1 (keep read copies before freeing — delays return to allocator).
3. LUF Approach 2 (keep read copies residing inside pcp/buddy allocator; flush
   lazily on reallocation or handle_mm_fault(VM_WRITE), skipping shootdowns
   when incidental TLB flushes occur).

Includes the LUF Debug Sanity Checker verifying zero stale-write hazards on
kmap() and {pte,pmd,pud}_mkwrite().
"""

from __future__ import annotations

import json
import random
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Set

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


@dataclass
class PageFrame:
    pfn: int
    tier: str  # "DRAM" or "CXL"
    mapped: bool = True  # False from unmap until the allocator hands the frame out again
    in_allocator: bool = False
    is_ro_unmapped: bool = False
    pending_shootdown_cpus: Set[int] = field(default_factory=set)
    version: int = 0


@dataclass
class CpuTlb:
    cpu_id: int
    entries: Dict[int, int] = field(default_factory=dict)  # pfn -> version
    size_limit: int = 64
    hits: int = 0
    misses: int = 0

    def access(self, pfn: int, current_version: int) -> bool:
        if pfn in self.entries:
            self.hits += 1
            return True
        self.misses += 1
        if len(self.entries) >= self.size_limit:
            oldest = next(iter(self.entries))
            del self.entries[oldest]
        self.entries[pfn] = current_version
        return False

    def flush_all(self) -> None:
        self.entries.clear()

    def flush_pfn(self, pfn: int) -> None:
        self.entries.pop(pfn, None)


class LufSimulator:
    def __init__(
        self,
        mode: str,
        num_cpus: int = 16,
        num_pages: int = 256,
        ro_ratio: float = 0.99,
        seed: int = 42,
        want_init_on_free: bool = False,
        skip_kasan_poison: bool = True,
    ) -> None:
        assert mode in {"vanilla", "luf_approach1", "luf_approach2"}
        if num_pages < 8:
            raise ValueError("num_pages must be at least 8")
        if mode == "luf_approach2" and (want_init_on_free or not skip_kasan_poison):
            raise ValueError("LUF Approach 2 requires want_init_on_free=False and skip_kasan_poison=True")
        self.mode = mode
        self.num_cpus = num_cpus
        self.ro_ratio = ro_ratio
        self.rng = random.Random(seed)
        self.cpus = [CpuTlb(i) for i in range(num_cpus)]
        self.pages = [
            PageFrame(pfn=i, tier="DRAM" if i < num_pages // 3 else "CXL")
            for i in range(num_pages)
        ]
        # Reclaim keeps a quarter of memory unmapped (free or held), like kswapd at WMARK_HIGH
        self.high_watermark = num_pages // 4
        self.free_pool: List[int] = []
        self.deferred_hold: List[int] = []  # Approach 1 deferred pre-free queue
        self.ipi_count = 0
        self.shootdown_calls = 0
        self.skipped_flushes = 0
        self.allocator_starvations = 0
        self.write_fault_flushes = 0
        self.sanity_violations = 0

    def _send_shootdown(self, pfn: int, target_cpus: Set[int]) -> None:
        if not target_cpus:
            return
        self.shootdown_calls += 1
        for cid in target_cpus:
            self.cpus[cid].flush_pfn(pfn)
            self.ipi_count += 1
        self.pages[pfn].pending_shootdown_cpus.clear()

    def incidental_context_switch_flush(self, cpu_id: int) -> None:
        """Simulates natural TLB flush on a CPU (e.g., process switch / ASID rollover)."""
        self.cpus[cpu_id].flush_all()
        for page in self.pages:
            if cpu_id in page.pending_shootdown_cpus:
                page.pending_shootdown_cpus.discard(cpu_id)
                if not page.pending_shootdown_cpus and page.is_ro_unmapped:
                    page.is_ro_unmapped = False
                    self.skipped_flushes += 1
                    if page.pfn in self.deferred_hold:
                        # Approach 1: nothing left to flush, so the frame can be freed now
                        self.deferred_hold.remove(page.pfn)
                        self._free(page.pfn)

    def _free(self, pfn: int) -> None:
        self.pages[pfn].in_allocator = True
        self.free_pool.append(pfn)

    def unmap_and_reclaim(self, pfn: int, is_ro: bool) -> None:
        page = self.pages[pfn]
        if not page.mapped:
            raise ValueError(f"page {pfn} is not mapped")
        page.mapped = False
        holders = {c.cpu_id for c in self.cpus if pfn in c.entries}

        if self.mode == "vanilla" or not is_ro:
            self._send_shootdown(pfn, holders)
            self._free(pfn)
            return

        # LUF path for Read-Only mapping
        page.pending_shootdown_cpus |= holders
        page.is_ro_unmapped = bool(page.pending_shootdown_cpus)

        if self.mode == "luf_approach1" and page.is_ro_unmapped:
            # Hold outside allocator -> reduces visible free pool
            self.deferred_hold.append(pfn)
        else:
            # Approach 2: immediately return to allocator while tracking pending CPUs
            self._free(pfn)

    def handle_mm_fault_write(self, pfn: int) -> None:
        """Models handle_mm_fault(): if (vma->vm_flags & VM_WRITE) luf_flush_mm(mm)."""
        page = self.pages[pfn]
        if page.pending_shootdown_cpus:
            self.write_fault_flushes += 1
            self._send_shootdown(pfn, set(page.pending_shootdown_cpus))
        page.is_ro_unmapped = False
        self._debug_sanity_check_mkwrite(pfn)

    def _debug_sanity_check_mkwrite(self, pfn: int) -> None:
        """LUF Debug Feature: verify no CPU retains a stale TLB entry on kmap/mkwrite.

        Looks at the TLBs themselves, not only at the pending mask, so a CPU that
        the mask forgot is caught too.
        """
        version = self.pages[pfn].version
        if self.pages[pfn].pending_shootdown_cpus or any(
            c.entries.get(pfn, version) != version for c in self.cpus
        ):
            self.sanity_violations += 1

    def allocate_page(self) -> int:
        """Take the oldest free frame, flush what is still pending, and map it for new data."""
        if self.free_pool:
            pfn = self.free_pool.pop(0)
        elif self.deferred_hold:
            # Approach 1: memory is there, but the allocator cannot see it until it is flushed
            self.allocator_starvations += 1
            pfn = self.deferred_hold.pop(0)
        else:
            raise MemoryError("no free page; unmap_and_reclaim() one first")

        page = self.pages[pfn]
        page.in_allocator = False
        if page.pending_shootdown_cpus:
            self._send_shootdown(pfn, set(page.pending_shootdown_cpus))
        page.is_ro_unmapped = False
        page.version += 1  # the frame holds new data: every older translation is stale
        page.mapped = True
        self._debug_sanity_check_mkwrite(pfn)
        return pfn

    def _random_mapped_pfn(self) -> int:
        while True:
            pfn = self.rng.randrange(len(self.pages))
            if self.pages[pfn].mapped:
                return pfn

    def run_workload(self, steps: int = 3000) -> Dict[str, float]:
        # Warm TLBs across CPUs
        for c in self.cpus:
            for _ in range(48):
                pfn = self._random_mapped_pfn()
                c.access(pfn, self.pages[pfn].version)

        for step in range(steps):
            # Memory accesses across CPUs
            for _ in range(4):
                cid = self.rng.randrange(self.num_cpus)
                pfn = self._random_mapped_pfn()
                self.cpus[cid].access(pfn, self.pages[pfn].version)

            # Heavy reclaim / DRAM<->CXL migration event
            target = self._random_mapped_pfn()
            is_ro = self.rng.random() < self.ro_ratio
            self.unmap_and_reclaim(target, is_ro=is_ro)

            # Periodic natural context switch TLB flush on a CPU
            if step % 3 == 0:
                self.incidental_context_switch_flush(self.rng.randrange(self.num_cpus))

            # Occasional write fault on a page
            if step % 25 == 0:
                self.handle_mm_fault_write(self._random_mapped_pfn())

            # New data (page-in or migration target) takes a frame once reclaim has reached the watermark
            if step >= self.high_watermark:
                self.allocate_page()

        total_hits = sum(c.hits for c in self.cpus)
        total_misses = sum(c.misses for c in self.cpus)
        miss_rate = (total_misses / max(total_hits + total_misses, 1)) * 100.0
        return {
            "mode": self.mode,
            "ipi_count": float(self.ipi_count),
            "shootdown_calls": float(self.shootdown_calls),
            "tlb_misses": float(total_misses),
            "tlb_miss_rate_pct": round(miss_rate, 2),
            "skipped_flushes": float(self.skipped_flushes),
            "allocator_starvations": float(self.allocator_starvations),
            "sanity_violations": float(self.sanity_violations),
        }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    res_v = LufSimulator("vanilla", num_cpus=16, num_pages=256, ro_ratio=0.99, seed=42).run_workload(3000)
    res_a1 = LufSimulator("luf_approach1", num_cpus=16, num_pages=256, ro_ratio=0.99, seed=42).run_workload(3000)
    res_a2 = LufSimulator("luf_approach2", num_cpus=16, num_pages=256, ro_ratio=0.99, seed=42).run_workload(3000)

    ipi_reduction_pct = round((1.0 - res_a2["ipi_count"] / max(res_v["ipi_count"], 1.0)) * 100.0, 2)

    bar_chart(
        title="TLB Shootdown IPIs: Vanilla vs. LUF Approach 1 & Approach 2",
        subtitle=f"16-CPU DRAM+CXL reclaim/migration simulation (99% RO unmaps) -> {ipi_reduction_pct}% IPI reduction",
        labels=["Vanilla Eager", "LUF Approach 1", "LUF Approach 2"],
        values=[res_v["ipi_count"], res_a1["ipi_count"], res_a2["ipi_count"]],
        y_label="Total TLB Shootdown IPIs",
        out_path=out_dir / "luf_ipi_comparison.svg",
        colors=["#f43f5e", "#f59e0b", "#34d399"],
    )

    # Sweep RO ratio to prove sensitivity
    ratios = [0.50, 0.80, 0.95, 0.99]
    v_ipis, luf_ipis = [], []
    for r in ratios:
        v_ipis.append(LufSimulator("vanilla", ro_ratio=r, seed=7).run_workload(1500)["ipi_count"])
        luf_ipis.append(LufSimulator("luf_approach2", ro_ratio=r, seed=7).run_workload(1500)["ipi_count"])

    grouped_bar_chart(
        title="LUF Sensitivity to Read-Only (RO) Mapping Ratio",
        subtitle="Higher RO ratio (typical Linux CoW workloads ~99%) yields dramatic TLB shootdown savings",
        categories=[f"RO {int(r * 100)}%" for r in ratios],
        series=[("Vanilla IPIs", v_ipis), ("LUF Approach 2 IPIs", luf_ipis)],
        y_label="TLB Shootdown IPIs",
        out_path=out_dir / "luf_ro_ratio_sweep.svg",
    )

    return {
        "vanilla": res_v,
        "luf_approach1": res_a1,
        "luf_approach2": res_a2,
        "ipi_reduction_pct": ipi_reduction_pct,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
