#!/usr/bin/env python3
"""PhD Year 2: Heterogeneous CXL.cache / CXL.mem Coherence (MESI + Host/Device Bias).

Simulates a CXL Type-2 coherent accelerator sharing Host-Managed Device Memory
(HDM-DB) with a Host CPU under a MESI directory/snoop protocol:
- Strict SWMR (Single-Writer Multiple-Reader) and Data-Value Coherence invariants
  checked after every single Host or Device memory transaction
- Host-Bias Mode: Device misses/upgrades must snoop the Host coherence directory
  over CXL.cache (PCIe/CXL round-trip penalty)
- Device-Bias Mode: Device accesses local HBM/DRAM directly at local memory latency
  without host snoops; Host accesses trigger device snoop or bias flip
- Benchmarks average latency (ns) and CXL.cache snoop traffic across accelerator
  locality ratios (0% to 100% device-owned accesses)
"""

from __future__ import annotations

import json
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart

# Modeled latencies (ns) representative of CXL 2.0/3.0 Type-2 accelerators
LAT_CACHE_HIT = 4
LAT_LOCAL_HBM = 45
LAT_CXL_SNOOP = 165
LAT_BIAS_FLIP = 220


@dataclass
class CacheLine:
    state: str = "I"  # M, E, S, I
    data: int = 0


class CXLCoherenceSystem:
    """Two-domain (Host CPU + CXL Type-2 Device) MESI + HDM-DB Bias Coherence Engine."""

    def __init__(self, num_lines: int = 64, bias_mode: str = "HOST_BIAS") -> None:
        if bias_mode not in ("HOST_BIAS", "DEVICE_BIAS"):
            raise ValueError(f"Invalid bias_mode: {bias_mode}")
        self.num_lines = num_lines
        self.bias_mode = bias_mode
        self.hdm_mem: List[int] = [0] * num_lines
        self.oracle_mem: List[int] = [0] * num_lines  # Ground-truth architectural value
        self.host_cache: List[CacheLine] = [CacheLine() for _ in range(num_lines)]
        self.dev_cache: List[CacheLine] = [CacheLine() for _ in range(num_lines)]
        self.total_latency_ns = 0
        self.cxl_snoops = 0
        self.bias_flips = 0
        self.ops = 0

    def check_invariants(self, addr: int) -> None:
        """Verify SWMR and Data-Value Coherence on cache line `addr`."""
        h = self.host_cache[addr]
        d = self.dev_cache[addr]
        # 1. SWMR: never both M/E, and M never coexists with S
        if h.state in ("M", "E") and d.state != "I":
            raise AssertionError(f"SWMR violation at {addr}: Host={h.state}, Dev={d.state}")
        if d.state in ("M", "E") and h.state != "I":
            raise AssertionError(f"SWMR violation at {addr}: Host={h.state}, Dev={d.state}")
        # 2. Data-Value Coherence: any valid copy equals oracle_mem
        truth = self.oracle_mem[addr]
        if h.state != "I" and h.data != truth:
            raise AssertionError(f"Stale Host data at {addr}: {h.data} != {truth}")
        if d.state != "I" and d.data != truth:
            raise AssertionError(f"Stale Device data at {addr}: {d.data} != {truth}")
        if h.state != "M" and d.state != "M" and self.hdm_mem[addr] != truth:
            raise AssertionError(f"Stale HDM memory at {addr}: {self.hdm_mem[addr]} != {truth}")

    def flip_bias(self, new_mode: str) -> None:
        """Flush dirty lines to HDM and switch HDM-DB bias mode."""
        if new_mode == self.bias_mode:
            return
        for addr in range(self.num_lines):
            if self.host_cache[addr].state == "M":
                self.hdm_mem[addr] = self.host_cache[addr].data
            if self.dev_cache[addr].state == "M":
                self.hdm_mem[addr] = self.dev_cache[addr].data
            self.host_cache[addr].state = "I"
            self.dev_cache[addr].state = "I"
        self.bias_mode = new_mode
        self.bias_flips += 1
        self.total_latency_ns += LAT_BIAS_FLIP

    def access(self, agent: str, op: str, addr: int, val: int = 0) -> int:
        """Execute a coherent READ or WRITE by 'HOST' or 'DEVICE' on line `addr`."""
        self.ops += 1
        mine = self.host_cache[addr] if agent == "HOST" else self.dev_cache[addr]
        peer = self.dev_cache[addr] if agent == "HOST" else self.host_cache[addr]
        # Does a miss require a cross-link CXL snoop?
        # In DEVICE_BIAS, Device misses hit local HBM directly if Host has no line (no host snoop!)
        # In HOST_BIAS, Device misses ALWAYS snoop Host directory over CXL.cache.
        if op == "READ":
            if mine.state in ("M", "E", "S"):
                self.total_latency_ns += LAT_CACHE_HIT
                res = mine.data
            else:
                if agent == "DEVICE" and self.bias_mode == "DEVICE_BIAS" and peer.state == "I":
                    # Fast device-local HBM read without CXL.cache host snoop!
                    mine.data = self.hdm_mem[addr]
                    mine.state = "E"
                    self.total_latency_ns += LAT_LOCAL_HBM
                else:
                    self.cxl_snoops += 1
                    self.total_latency_ns += LAT_CXL_SNOOP
                    if peer.state == "M":
                        self.hdm_mem[addr] = peer.data
                        peer.state = "S"
                        mine.data = peer.data
                        mine.state = "S"
                    elif peer.state in ("E", "S"):
                        peer.state = "S"
                        mine.data = peer.data
                        mine.state = "S"
                    else:
                        mine.data = self.hdm_mem[addr]
                        mine.state = "E"
                res = mine.data
            self.check_invariants(addr)
            return res

        if op == "WRITE":
            if mine.state in ("M", "E"):
                mine.state = "M"
                mine.data = val
                self.total_latency_ns += LAT_CACHE_HIT
            else:
                if agent == "DEVICE" and self.bias_mode == "DEVICE_BIAS" and peer.state == "I":
                    # Fast device-local HBM ownership upgrade without host snoop!
                    mine.state = "M"
                    mine.data = val
                    self.total_latency_ns += LAT_LOCAL_HBM
                else:
                    self.cxl_snoops += 1
                    self.total_latency_ns += LAT_CXL_SNOOP
                    if peer.state == "M":
                        self.hdm_mem[addr] = peer.data
                    peer.state = "I"
                    mine.state = "M"
                    mine.data = val
            self.oracle_mem[addr] = val
            self.check_invariants(addr)
            return val

        raise ValueError(f"Unknown op: {op}")


def run_workload(device_share: float, bias_mode: str, num_ops: int = 800, seed: int = 2026) -> Dict[str, float]:
    rng = random.Random(seed)
    sys_cxl = CXLCoherenceSystem(num_lines=32, bias_mode=bias_mode)
    # Cold-miss heavy streaming across 32 lines (periodically flush via address rotation)
    for step in range(num_ops):
        agent = "DEVICE" if rng.random() < device_share else "HOST"
        op = "WRITE" if rng.random() < 0.4 else "READ"
        addr = rng.randrange(32)
        sys_cxl.access(agent, op, addr, val=step + 1)
        # Simulate working-set eviction every 16 ops so bias mode dominates miss path
        if step % 16 == 15:
            ev = rng.randrange(32)
            for c in (sys_cxl.host_cache[ev], sys_cxl.dev_cache[ev]):
                if c.state == "M":
                    sys_cxl.hdm_mem[ev] = c.data
                c.state = "I"
    return {
        "avg_latency_ns": round(sys_cxl.total_latency_ns / sys_cxl.ops, 2),
        "cxl_snoops": sys_cxl.cxl_snoops,
        "snoop_rate": round(sys_cxl.cxl_snoops / sys_cxl.ops, 3),
    }


def run_benchmarks() -> Dict[str, object]:
    shares = [0.0, 0.25, 0.5, 0.75, 1.0]
    rows: List[Dict[str, object]] = []
    for sh in shares:
        hb = run_workload(device_share=sh, bias_mode="HOST_BIAS")
        db = run_workload(device_share=sh, bias_mode="DEVICE_BIAS")
        rows.append(
            {
                "device_share_pct": int(sh * 100),
                "host_bias_ns": hb["avg_latency_ns"],
                "device_bias_ns": db["avg_latency_ns"],
                "host_bias_snoops": hb["cxl_snoops"],
                "device_bias_snoops": db["cxl_snoops"],
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="CXL Type-2 Average Memory Latency: Host-Bias vs Device-Bias",
        subtitle="Device-Bias eliminates CXL.cache host snoops on accelerator-local HDM misses",
        x_labels=[f"{r['device_share_pct']}% Dev" for r in rows],
        series=[
            ("Host-Bias Mode (ns)", [float(r["host_bias_ns"]) for r in rows]),
            ("Device-Bias Mode (ns)", [float(r["device_bias_ns"]) for r in rows]),
        ],
        y_label="Avg Latency (ns)",
        out_path=charts_dir / "cxl_bias_latency.svg",
    )

    grouped_bar_chart(
        title="CXL.cache Cross-Link Snoop Traffic (800 Coherent Ops)",
        subtitle="Device-Bias collapses cross-link snoops to zero under 100% accelerator locality",
        categories=[f"{r['device_share_pct']}% Dev" for r in rows],
        series=[
            ("Host-Bias Snoops", [float(r["host_bias_snoops"]) for r in rows]),
            ("Device-Bias Snoops", [float(r["device_bias_snoops"]) for r in rows]),
        ],
        y_label="CXL.cache Snoops",
        out_path=charts_dir / "cxl_snoop_traffic.svg",
    )

    return {"bias_comparison": rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
