#!/usr/bin/env python3
"""Kernel-Bypass CXL 3.0 Pooled Memory Allocator & Hot-Page Tiering Simulator.

Implements:
1. Disaggregated CXL 3.0 Type-3 memory pool shared across multiple hosts via a
   CXL switch, supporting dynamic 2 MB huge-page slab leasing and reclamation.
2. Three memory access paths:
   - Static Local Partitioning (fixed per-host DRAM; overflows spill to NVMe swap)
   - Kernel-Path NUMA Page-Fault Migration (page fault + TLB shootdown + copy)
   - Kernel-Bypass CXL.mem Tiered Allocator (direct user-space cacheline load/store
     over CXL.mem + asynchronous epoch-based hot-page promotion into local DRAM)
3. Benchmarks effective access latency across local-DRAM working-set ratios and
   cluster memory utilization under skewed multi-tenant workloads.
"""

from __future__ import annotations

import json
import random
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart

# Hardware latency constants (nanoseconds)
LOCAL_DRAM_NS = 85.0
CXL_ONE_HOP_NS = 210.0
KERNEL_FAULT_MIGRATE_NS = 4800.0
NVME_SWAP_NS = 18500.0


@dataclass
class SlabLease:
    slab_id: int
    owner_host: int
    size_mb: int = 2
    access_count: int = 0
    in_local_dram: bool = False


class CXLPoolManager:
    """CXL 3.0 Type-3 switch fabric managing shared memory slabs across hosts."""

    def __init__(self, total_pool_slabs: int) -> None:
        self.total_pool_slabs = total_pool_slabs
        self.free_slabs: List[int] = list(range(total_pool_slabs))
        self.leases: Dict[int, SlabLease] = {}

    def lease_slab(self, host_id: int) -> SlabLease | None:
        if not self.free_slabs:
            return None
        slab_id = self.free_slabs.pop()
        lease = SlabLease(slab_id=slab_id, owner_host=host_id, in_local_dram=False)
        self.leases[slab_id] = lease
        return lease

    def release_slab(self, slab_id: int) -> None:
        if slab_id in self.leases:
            del self.leases[slab_id]
            self.free_slabs.append(slab_id)

    @property
    def allocated_slabs(self) -> int:
        return len(self.leases)

    @property
    def utilization_pct(self) -> float:
        return (len(self.leases) / max(1, self.total_pool_slabs)) * 100.0


@dataclass
class HostAllocator:
    """Host-side tiered memory allocator with local DRAM + CXL pooled slabs."""

    host_id: int
    local_dram_capacity: int
    pool: CXLPoolManager
    local_pages: Set[int] = field(default_factory=set)
    cxl_pages: Dict[int, SlabLease] = field(default_factory=dict)
    swap_pages: Set[int] = field(default_factory=set)
    access_counts: Dict[int, int] = field(default_factory=dict)

    def allocate_pages(self, count: int, use_cxl_pool: bool = True) -> int:
        allocated = 0
        for pid in range(count):
            if len(self.local_pages) < self.local_dram_capacity:
                self.local_pages.add(pid)
                allocated += 1
            elif use_cxl_pool:
                lease = self.pool.lease_slab(self.host_id)
                if lease is not None:
                    self.cxl_pages[pid] = lease
                    allocated += 1
                else:
                    self.swap_pages.add(pid)
            else:
                self.swap_pages.add(pid)
        return allocated

    def promote_hot_pages(self, epoch_budget: int = 8) -> int:
        """Asynchronously promote hottest CXL pages into local DRAM (evicting cold local pages)."""
        if not self.cxl_pages or not self.local_pages:
            return 0
        hot_cxl = sorted(
            self.cxl_pages.keys(),
            key=lambda p: self.access_counts.get(p, 0),
            reverse=True,
        )[:epoch_budget]
        cold_local = sorted(
            self.local_pages,
            key=lambda p: self.access_counts.get(p, 0),
        )[:epoch_budget]
        promoted = 0
        for c_pid, l_pid in zip(hot_cxl, cold_local):
            if self.access_counts.get(c_pid, 0) > self.access_counts.get(l_pid, 0):
                lease = self.cxl_pages.pop(c_pid)
                self.local_pages.remove(l_pid)
                self.local_pages.add(c_pid)
                self.cxl_pages[l_pid] = lease
                promoted += 1
        return promoted


def generate_zipf_trace(num_pages: int, num_accesses: int, hot_fraction: float, seed: int = 42) -> List[int]:
    """Generate skewed memory trace where 85% of accesses hit `hot_fraction` of pages."""
    rng = random.Random(seed)
    hot_count = max(1, int(num_pages * hot_fraction))
    # Place hot pages at the high end so initial placement puts them in CXL/swap
    hot_pages = list(range(num_pages - hot_count, num_pages))
    cold_pages = list(range(0, num_pages - hot_count)) or hot_pages
    trace: List[int] = []
    for _ in range(num_accesses):
        if rng.random() < 0.85:
            trace.append(rng.choice(hot_pages))
        else:
            trace.append(rng.choice(cold_pages))
    return trace


def simulate_access_mode(
    mode: str,
    total_pages: int,
    local_dram_pages: int,
    trace: List[int],
) -> Dict[str, float]:
    """Simulate memory access latency for static, kernel-fault, or kernel-bypass CXL."""
    pool = CXLPoolManager(total_pool_slabs=total_pages * 2)
    host = HostAllocator(host_id=0, local_dram_capacity=local_dram_pages, pool=pool)
    use_cxl = mode != "static_partition"
    host.allocate_pages(total_pages, use_cxl_pool=use_cxl)

    latencies: List[float] = []
    migrations = 0
    for step, pid in enumerate(trace):
        host.access_counts[pid] = host.access_counts.get(pid, 0) + 1
        if pid in host.local_pages:
            latencies.append(LOCAL_DRAM_NS)
        elif pid in host.cxl_pages:
            if mode == "kernel_fault_migrate":
                # Kernel traps on PROT_NONE hint page, pays fault + TLB shootdown + copy
                latencies.append(KERNEL_FAULT_MIGRATE_NS)
                # Synchronous promotion on fault
                cold = min(host.local_pages, key=lambda p: host.access_counts.get(p, 0))
                lease = host.cxl_pages.pop(pid)
                host.local_pages.remove(cold)
                host.local_pages.add(pid)
                host.cxl_pages[cold] = lease
                migrations += 1
            else:
                # Kernel-bypass CXL.mem direct load/store without trap
                latencies.append(CXL_ONE_HOP_NS)
        else:
            latencies.append(NVME_SWAP_NS)

        # Epoch-based asynchronous hot-page promotion for kernel-bypass CXL
        if mode == "cxl_kernel_bypass" and (step + 1) % 256 == 0:
            migrations += host.promote_hot_pages(epoch_budget=16)

    latencies.sort()
    avg_ns = sum(latencies) / len(latencies)
    p99_ns = latencies[int(len(latencies) * 0.99)]
    return {
        "avg_ns": round(avg_ns, 1),
        "p99_ns": round(p99_ns, 1),
        "migrations": float(migrations),
    }


def simulate_cluster_utilization(demands_gb: List[int], local_per_host_gb: int, pool_gb: int) -> Dict[str, float]:
    """Compare stranded memory & fulfilled demand: Static Partition vs CXL Pooled Fabric."""
    total_cluster_mem = local_per_host_gb * len(demands_gb) + pool_gb
    # Static: split total_cluster_mem equally across hosts
    static_per_host = total_cluster_mem // len(demands_gb)
    static_fulfilled = sum(min(d, static_per_host) for d in demands_gb)
    static_stranded = sum(max(0, static_per_host - d) for d in demands_gb)

    # CXL Pooled: each host gets local_per_host_gb + dynamic lease from pool_gb
    pool_mgr = CXLPoolManager(total_pool_slabs=pool_gb)
    cxl_fulfilled = 0
    for h_idx, d in enumerate(demands_gb):
        local_used = min(d, local_per_host_gb)
        overflow = max(0, d - local_per_host_gb)
        leased = 0
        for _ in range(overflow):
            if pool_mgr.lease_slab(h_idx) is not None:
                leased += 1
        cxl_fulfilled += local_used + leased
    cxl_stranded = total_cluster_mem - cxl_fulfilled

    total_demand = sum(demands_gb)
    return {
        "total_demand_gb": float(total_demand),
        "total_capacity_gb": float(total_cluster_mem),
        "static_fulfilled_pct": round((static_fulfilled / total_demand) * 100.0, 1),
        "cxl_fulfilled_pct": round((cxl_fulfilled / total_demand) * 100.0, 1),
        "static_stranded_gb": float(static_stranded),
        "cxl_stranded_gb": float(cxl_stranded),
        "pool_utilization_pct": round(pool_mgr.utilization_pct, 1),
    }


def run_benchmark() -> Dict[str, object]:
    t0 = time.perf_counter()
    total_pages = 200
    trace = generate_zipf_trace(num_pages=total_pages, num_accesses=6000, hot_fraction=0.25, seed=7)

    local_ratios = [0.2, 0.35, 0.5, 0.7, 0.9]
    latency_rows: List[Dict[str, object]] = []
    for ratio in local_ratios:
        local_cap = int(total_pages * ratio)
        r_static = simulate_access_mode("static_partition", total_pages, local_cap, trace)
        r_kernel = simulate_access_mode("kernel_fault_migrate", total_pages, local_cap, trace)
        r_bypass = simulate_access_mode("cxl_kernel_bypass", total_pages, local_cap, trace)
        latency_rows.append(
            {
                "local_dram_pct": int(ratio * 100),
                "static_avg_ns": r_static["avg_ns"],
                "kernel_avg_ns": r_kernel["avg_ns"],
                "cxl_bypass_avg_ns": r_bypass["avg_ns"],
                "cxl_bypass_p99_ns": r_bypass["p99_ns"],
            }
        )

    # Skewed 4-host multi-tenant scenarios
    scenarios = [
        ("Balanced", [64, 64, 64, 64]),
        ("1-Hot Host", [144, 40, 40, 32]),
        ("2-Hot Hosts", [112, 104, 24, 16]),
        ("Burst Spike", [168, 32, 28, 28]),
    ]
    cluster_rows: List[Dict[str, object]] = []
    for label, demands in scenarios:
        res = simulate_cluster_utilization(demands, local_per_host_gb=32, pool_gb=128)
        cluster_rows.append({"scenario": label, **res})

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="Effective Memory Access Latency vs. Local DRAM Ratio",
        subtitle="Kernel-Bypass CXL.mem + Epoch Tiering vs. Kernel Page-Fault Migration (6,000 hot/cold accesses)",
        x_labels=[f"{r['local_dram_pct']}%" for r in latency_rows],
        series=[
            ("Kernel Fault Migration (ns)", [float(r["kernel_avg_ns"]) for r in latency_rows]),
            ("Kernel-Bypass CXL.mem (ns)", [float(r["cxl_bypass_avg_ns"]) for r in latency_rows]),
            ("CXL Bypass p99 (ns)", [float(r["cxl_bypass_p99_ns"]) for r in latency_rows]),
        ],
        y_label="Latency (ns)",
        out_path=charts_dir / "cxl_access_latency.svg",
    )

    grouped_bar_chart(
        title="Multi-Tenant Demand Fulfilled: Static Partition vs. CXL 3.0 Pool",
        subtitle="4 hosts, 256 GB total cluster memory (32 GB local/host + 128 GB shared CXL pool)",
        categories=[str(r["scenario"]) for r in cluster_rows],
        series=[
            ("Static Partition (%)", [float(r["static_fulfilled_pct"]) for r in cluster_rows]),
            ("CXL 3.0 Pooled (%)", [float(r["cxl_fulfilled_pct"]) for r in cluster_rows]),
        ],
        y_label="Demand Fulfilled (%)",
        out_path=charts_dir / "cxl_cluster_utilization.svg",
    )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "latency_rows": latency_rows,
        "cluster_rows": cluster_rows,
        "benchmark_ms": elapsed_ms,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), indent=2))
