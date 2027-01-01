#!/usr/bin/env python3
"""Master's Year 2: Networking — DPDK Poll Mode Driver (PMD) vs. Kernel Interrupt Stack.

Implements:
1. Lock-Free Single-Producer/Single-Consumer Ring Buffer (`RteRing`) and
   batched burst RX/TX (`rx_burst` up to 32 packets) modeling DPDK's Poll Mode
   Driver (PMD) with pre-allocated hugepage mbuf pools.
2. Cycle-budget model of a 3.0 GHz CPU core, with assumed cycle costs, comparing:
   - Linux Kernel Interrupt-Driven NAPI stack (IRQ + context switch + sk_buff
     alloc/free + protocol overhead)
   - DPDK PMD across burst sizes B in {1, 4, 8, 16, 32} (amortized PCIe MMIO
     doorbell + I-cache locality + zero interrupts).
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart


class RteRing:
    """Power-of-two lock-free SPSC ring buffer modeling DPDK rte_ring."""

    def __init__(self, capacity: int = 1024) -> None:
        assert capacity > 0 and (capacity & (capacity - 1)) == 0
        self.capacity = capacity
        self.mask = capacity - 1
        self.buf: List[int] = [0] * capacity
        self.head = 0
        self.tail = 0

    def enqueue_burst(self, packets: List[int]) -> int:
        free = self.capacity - (self.tail - self.head)
        n = min(len(packets), free)
        for i in range(n):
            self.buf[(self.tail + i) & self.mask] = packets[i]
        self.tail += n
        return n

    def dequeue_burst(self, max_burst: int) -> List[int]:
        avail = self.tail - self.head
        n = min(max_burst, avail)
        out = [self.buf[(self.head + i) & self.mask] for i in range(n)]
        self.head += n
        return out


@dataclass
class PathResult:
    offered_mpps: float
    delivered_mpps: float
    drop_rate_pct: float
    cycles_per_pkt: float


def simulate_packet_forwarding(
    mode: str,
    offered_mpps: float,
    burst_size: int = 32,
    core_ghz: float = 3.0,
) -> PathResult:
    """Throughput and drop rate of one core whose cost per packet is a fixed cycle count.

    The cycle costs are assumed typical values, not measurements. 4,096 packets also pass
    through an RteRing in bursts of `burst_size` to check the ring at that burst size.
    """
    if not 1 <= burst_size <= 1024:
        raise ValueError(f"burst_size must be between 1 and 1024, got {burst_size}")
    cycles_per_sec = core_ghz * 1e9
    if mode == "kernel_irq":
        # Hardware IRQ + context switch + sk_buff alloc/free + netstack (~2,150 cycles/pkt)
        cycles_per_pkt = 2150.0
    elif mode == "dpdk_pmd":
        # Amortized PCIe descriptor doorbell (120 cycles / burst) + L1-hot mbuf forward (~65 cycles/pkt)
        cycles_per_pkt = 65.0 + (120.0 / max(burst_size, 1))
    else:
        raise ValueError(f"Unknown mode: {mode}")

    ring = RteRing(capacity=1024)
    total_pkts = 4096
    for start in range(0, total_pkts, burst_size):
        batch = list(range(start, min(start + burst_size, total_pkts)))
        if ring.enqueue_burst(batch) != len(batch) or ring.dequeue_burst(burst_size) != batch:
            raise RuntimeError("RteRing lost or reordered packets")

    max_mpps = (cycles_per_sec / cycles_per_pkt) / 1e6
    delivered_mpps = min(offered_mpps, max_mpps)
    drop_pct = max(0.0, (1.0 - delivered_mpps / offered_mpps) * 100.0)
    return PathResult(
        offered_mpps=offered_mpps,
        delivered_mpps=round(delivered_mpps, 2),
        drop_rate_pct=round(drop_pct, 2),
        cycles_per_pkt=round(cycles_per_pkt, 1),
    )


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    offered = [1.0, 2.0, 5.0, 10.0, 14.88, 20.0]  # 14.88 Mpps = 10GbE 64B line rate
    kernel_res = [simulate_packet_forwarding("kernel_irq", r, burst_size=1) for r in offered]
    dpdk_b1 = [simulate_packet_forwarding("dpdk_pmd", r, burst_size=1) for r in offered]
    dpdk_b32 = [simulate_packet_forwarding("dpdk_pmd", r, burst_size=32) for r in offered]

    line_chart(
        title="Single-Core L3 Forwarding Throughput: Kernel IRQ vs. DPDK PMD (3.0 GHz)",
        subtitle="Cycle-cost model, 64B packets: DPDK burst=32 keeps 10GbE line rate (14.88 Mpps), the kernel stops at 1.4 Mpps",
        x_labels=[f"{r}M" for r in offered],
        series=[
            ("DPDK PMD (Burst=32)", [r.delivered_mpps for r in dpdk_b32]),
            ("DPDK PMD (Burst=1)", [r.delivered_mpps for r in dpdk_b1]),
            ("Kernel IRQ/NAPI", [r.delivered_mpps for r in kernel_res]),
        ],
        y_label="Sustained Throughput (Mpps)",
        out_path=out_dir / "dpdk_vs_kernel_throughput.svg",
    )

    bursts = [1, 4, 8, 16, 32]
    dpdk_cycles = [simulate_packet_forwarding("dpdk_pmd", 10.0, b).cycles_per_pkt for b in bursts]
    bar_chart(
        title="DPDK PMD CPU Cycles per Packet vs. RX/TX Burst Size",
        subtitle="Amortizing PCIe MMIO descriptor updates across 32-packet bursts cuts cost from 185 to 68.8 cycles/pkt",
        labels=[f"B={b}" for b in bursts] + ["Kernel IRQ"],
        values=dpdk_cycles + [2150.0],
        y_label="CPU Cycles / Packet",
        out_path=out_dir / "dpdk_cycles_per_packet.svg",
        colors=["#38bdf8", "#38bdf8", "#34d399", "#34d399", "#22d3ee", "#f43f5e"],
    )

    return {
        "throughput_scaling": [
            {
                "offered_mpps": r,
                "kernel_mpps": k.delivered_mpps,
                "dpdk_b1_mpps": d1.delivered_mpps,
                "dpdk_b32_mpps": d32.delivered_mpps,
                "kernel_drop_pct": k.drop_rate_pct,
                "dpdk_b32_drop_pct": d32.drop_rate_pct,
            }
            for r, k, d1, d32 in zip(offered, kernel_res, dpdk_b1, dpdk_b32)
        ],
        "cycles_by_burst": {f"B={b}": c for b, c in zip(bursts, dpdk_cycles)},
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
