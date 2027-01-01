#!/usr/bin/env python3
"""Master's Year 2: Storage Systems — NVMe Zoned Namespaces (ZNS) vs. Conventional FTL SSD.

Simulates:
1. Conventional Block-Interface SSD with Flash Translation Layer (FTL) and
   Greedy Garbage Collection (GC): random overwrites fragment erase blocks,
   forcing GC to copy valid pages before erasing, inflating Write Amplification
   Factor (WAF) and p99 write latency as utilization rises.
2. NVMe ZNS SSD (Sequential-Write-Only Zones + Zone Append + Zone Reset):
   host-managed log-structured placement aligns data lifetimes to zones,
   achieving WAF = 1.00 and eliminating device-side GC tail-latency spikes.
3. The same random overwrites on ZNS through a host-side log: the drive still never
   copies data, but the host must move live pages before it resets a zone.
"""

from __future__ import annotations

import json
import random
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


@dataclass
class FlashBlock:
    block_id: int
    pages_per_block: int
    slots: List[Optional[int]] = field(default_factory=list)  # LBA stored or None if invalid/free
    write_ptr: int = 0

    def __post_init__(self) -> None:
        if not self.slots:
            self.slots = [None] * self.pages_per_block

    @property
    def valid_count(self) -> int:
        return sum(1 for x in self.slots[: self.write_ptr] if x is not None)

    @property
    def is_full(self) -> bool:
        return self.write_ptr >= self.pages_per_block


class ConventionalFTLSSD:
    """Block-interface SSD with page-level FTL and greedy garbage collection."""

    def __init__(self, num_blocks: int, pages_per_block: int) -> None:
        self.pages_per_block = pages_per_block
        self.blocks = [FlashBlock(i, pages_per_block) for i in range(num_blocks)]
        self.lba_to_ppa: Dict[int, tuple[int, int]] = {}
        self.active_block = 0
        self.free_blocks: List[int] = list(range(1, num_blocks))
        self.host_writes = 0
        self.flash_writes = 0
        self.gc_copies = 0
        self.erases = 0
        self.latencies_us: List[float] = []

    def _allocate_block(self) -> int:
        if not self.free_blocks:
            self._run_greedy_gc()
        return self.free_blocks.pop(0)

    def _run_greedy_gc(self) -> float:
        """Select full block with minimum valid pages, copy survivors, erase."""
        candidates = [b for b in self.blocks if b.block_id != self.active_block and b.is_full]
        victim = min(candidates, key=lambda b: b.valid_count)
        valid_lbas = [lba for lba in victim.slots if lba is not None]

        # Erase victim after migrating valid pages to a spare/active block
        extra_latency_us = 1500.0  # NAND block erase latency (~1.5 ms)
        victim.slots = [None] * self.pages_per_block
        victim.write_ptr = 0
        self.erases += 1
        self.free_blocks.append(victim.block_id)

        for lba in valid_lbas:
            self._write_internal(lba, is_gc=True)
            extra_latency_us += 60.0  # page read + program
        return extra_latency_us

    def _write_internal(self, lba: int, is_gc: bool) -> float:
        gc_lat = 0.0
        while self.blocks[self.active_block].is_full:
            if not self.free_blocks:
                gc_lat += self._run_greedy_gc()
            if self.blocks[self.active_block].is_full and self.free_blocks:
                self.active_block = self.free_blocks.pop(0)

        blk = self.blocks[self.active_block]
        # Invalidate previous physical page if LBA existed
        if lba in self.lba_to_ppa:
            old_b, old_p = self.lba_to_ppa[lba]
            self.blocks[old_b].slots[old_p] = None

        page_idx = blk.write_ptr
        blk.slots[page_idx] = lba
        blk.write_ptr += 1
        self.lba_to_ppa[lba] = (blk.block_id, page_idx)
        self.flash_writes += 1
        if is_gc:
            self.gc_copies += 1
        return 45.0 + gc_lat  # base NAND page program ~45 us

    def write(self, lba: int) -> float:
        self.host_writes += 1
        lat = self._write_internal(lba, is_gc=False)
        self.latencies_us.append(lat)
        return lat

    @property
    def waf(self) -> float:
        return self.flash_writes / max(self.host_writes, 1)


class ZNSDrive:
    """NVMe Zoned Namespaces (ZNS) drive enforcing sequential zone appends & explicit resets."""

    def __init__(self, num_zones: int, pages_per_zone: int) -> None:
        self.pages_per_zone = pages_per_zone
        self.write_ptrs: List[int] = [0] * num_zones
        self.zone_data: List[List[int]] = [[] for _ in range(num_zones)]
        self.host_writes = 0
        self.flash_writes = 0
        self.zone_resets = 0
        self.latencies_us: List[float] = []

    def zone_append(self, zone_id: int, key: int) -> int:
        """Append sequentially at zone write pointer; raises if zone is full."""
        wp = self.write_ptrs[zone_id]
        if wp >= self.pages_per_zone:
            raise RuntimeError(f"Zone {zone_id} is full; explicit zone_reset required")
        self.zone_data[zone_id].append(key)
        self.write_ptrs[zone_id] = wp + 1
        self.host_writes += 1
        self.flash_writes += 1
        self.latencies_us.append(45.0)
        return wp

    def zone_reset(self, zone_id: int) -> None:
        """Reset zone write pointer to 0 in a single NVMe command (zero device GC)."""
        self.zone_data[zone_id].clear()
        self.write_ptrs[zone_id] = 0
        self.zone_resets += 1

    @property
    def waf(self) -> float:
        return self.flash_writes / max(self.host_writes, 1)


class HostLogOnZNS:
    """Log-structured host store on a ZNS drive, for updates whose lifetimes do not match zones.

    Live pages must be appended elsewhere before their zone may be reset, so the copying
    that an FTL does inside the drive is done here by the host.
    """

    def __init__(self, num_zones: int, pages_per_zone: int) -> None:
        self.drive = ZNSDrive(num_zones, pages_per_zone)
        self.location: Dict[int, tuple[int, int]] = {}
        self.live: List[Dict[int, int]] = [{} for _ in range(num_zones)]  # zone -> {page: key}
        self.active = 0
        self.empty: List[int] = list(range(1, num_zones))
        self.user_writes = 0

    def _append(self, key: int) -> None:
        if self.drive.write_ptrs[self.active] >= self.drive.pages_per_zone:
            self.active = self.empty.pop(0)
        if key in self.location:
            old_zone, old_page = self.location[key]
            self.live[old_zone].pop(old_page)
        page = self.drive.zone_append(self.active, key)
        self.live[self.active][page] = key
        self.location[key] = (self.active, page)

    def write(self, key: int) -> None:
        self.user_writes += 1
        self._append(key)
        while len(self.empty) < 2:  # one zone to clean into, one in reserve
            full = [
                z
                for z, wp in enumerate(self.drive.write_ptrs)
                if z != self.active and wp >= self.drive.pages_per_zone
            ]
            victim = min(full, key=lambda z: len(self.live[z]))
            if len(self.live[victim]) >= self.drive.pages_per_zone:
                raise RuntimeError("No space: every full zone holds only live pages")
            for moved in list(self.live[victim].values()):
                self._append(moved)
            self.drive.zone_reset(victim)
            self.empty.append(victim)

    def read_all(self) -> Dict[int, int]:
        """Key stored at each recorded location, for checking that no live page was lost."""
        return {key: self.drive.zone_data[z][page] for key, (z, page) in self.location.items()}


def percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, int(len(s) * pct / 100.0))
    return s[idx]


def run_utilization_experiment(utilization: float, seed: int = 42) -> Dict[str, float]:
    num_blocks = 40
    pages_per_block = 32
    total_pages = num_blocks * pages_per_block
    logical_pages = int(total_pages * utilization)
    rng = random.Random(seed)

    # 1. Conventional FTL: prefill logical space, then execute 4,000 random overwrites
    ftl = ConventionalFTLSSD(num_blocks=num_blocks, pages_per_block=pages_per_block)
    for lba in range(logical_pages):
        ftl.write(lba)
    ftl.latencies_us.clear()
    ftl.host_writes = 0
    ftl.flash_writes = 0
    overwrites = [rng.randrange(logical_pages) for _ in range(4000)]
    for lba in overwrites:
        ftl.write(lba)

    # 2. ZNS SSD, zone-aligned lifetimes: a whole zone has expired by the time it is reset
    zns = ZNSDrive(num_zones=num_blocks, pages_per_zone=pages_per_block)
    active_zone = 0
    for step in range(4000):
        if zns.write_ptrs[active_zone] >= pages_per_block:
            active_zone = (active_zone + 1) % num_blocks
            if zns.write_ptrs[active_zone] >= pages_per_block:
                zns.zone_reset(active_zone)
        zns.zone_append(active_zone, step)

    # 3. ZNS SSD, the FTL's own random overwrites: the host cleans zones itself
    host = HostLogOnZNS(num_zones=num_blocks, pages_per_zone=pages_per_block)
    for lba in range(logical_pages):
        host.write(lba)
    host.user_writes = 0
    host.drive.flash_writes = 0
    for lba in overwrites:
        host.write(lba)
    assert host.read_all() == {lba: lba for lba in range(logical_pages)}

    return {
        "utilization_pct": round(utilization * 100.0, 1),
        "ftl_waf": round(ftl.waf, 2),
        "zns_waf": round(zns.waf, 2),
        "zns_host_cleaning_waf": round(host.drive.flash_writes / host.user_writes, 2),
        "ftl_p99_us": round(percentile(ftl.latencies_us, 99.0), 1),
        "zns_p99_us": round(percentile(zns.latencies_us, 99.0), 1),
        "ftl_erases": float(ftl.erases),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    utils = [0.50, 0.65, 0.75, 0.85, 0.90]
    results = [run_utilization_experiment(u, seed=100 + idx) for idx, u in enumerate(utils)]

    line_chart(
        title="Write Amplification Factor (WAF): Conventional FTL vs. NVMe ZNS",
        subtitle="4,000 updates on 40 blocks: ZNS stays at 1.00x only when whole zones expire together",
        x_labels=[f"{int(r['utilization_pct'])}%" for r in results],
        series=[
            ("Conventional FTL (Greedy GC)", [r["ftl_waf"] for r in results]),
            ("ZNS, Zone-Aligned Lifetimes", [r["zns_waf"] for r in results]),
            ("ZNS, Random Overwrites (Host Cleaning)", [r["zns_host_cleaning_waf"] for r in results]),
        ],
        y_label="Write Amplification Factor (x)",
        out_path=out_dir / "zns_vs_ftl_waf.svg",
    )

    grouped_bar_chart(
        title="p99 Write Tail Latency: FTL Garbage Collection Stalls vs. ZNS",
        subtitle="Device-side NAND block erase + valid-page migration stalls conventional FTL tail latency",
        categories=[f"{int(r['utilization_pct'])}% Fill" for r in results],
        series=[
            ("FTL p99 (us)", [r["ftl_p99_us"] for r in results]),
            ("ZNS p99 (us)", [r["zns_p99_us"] for r in results]),
        ],
        y_label="p99 Write Latency (microseconds)",
        out_path=out_dir / "zns_tail_latency.svg",
    )

    return {"experiments": results}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
