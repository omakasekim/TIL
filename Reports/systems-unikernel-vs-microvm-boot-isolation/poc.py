#!/usr/bin/env python3
"""Unikernel vs. MicroVM vs. Container Boot Latency, Memory & Isolation Simulator.

Implements:
1. Phase-by-phase cold-start boot latency simulator across 4 cloud isolation
   architectures:
   - Traditional VM (QEMU/KVM + BIOS/UEFI + full Linux + systemd)
   - MicroVM (Firecracker minimal VMM + direct Linux kernel boot + minimal init)
   - Container (runc + Linux namespaces/cgroups on shared host kernel)
   - Unikernel (single-address-space LibOS linked directly with application)
2. Multi-Tenant Density & Isolation Tradeoff Model:
   - Per-instance memory overhead (MiB), max instances on a 16 GiB host,
     Trusted Computing Base (TCB KLOC) / exposed kernel syscalls, and hardware
     virtualization boundary (VMX/EPT vs. shared kernel).
3. Serverless Burst Cold-Start Workload Simulation:
   - Discrete-event simulation of 200 concurrent serverless function invocations
     measuring p50/p99 cold-start latency and host RAM utilization.
"""

from __future__ import annotations

import json
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


@dataclass(frozen=True)
class RuntimeProfile:
    name: str
    vmm_firmware_ms: float
    kernel_init_ms: float
    userspace_init_ms: float
    app_start_ms: float
    base_mem_mib: float
    app_mem_mib: float
    exposed_syscalls: int
    hw_isolation: bool  # True = VT-x/EPT hardware boundary; False = shared host kernel

    @property
    def total_boot_ms(self) -> float:
        return self.vmm_firmware_ms + self.kernel_init_ms + self.userspace_init_ms + self.app_start_ms

    @property
    def total_mem_mib(self) -> float:
        return self.base_mem_mib + self.app_mem_mib


PROFILES: List[RuntimeProfile] = [
    RuntimeProfile("Traditional VM", 420.0, 680.0, 950.0, 45.0, 256.0, 16.0, 350, True),
    RuntimeProfile("MicroVM (Firecracker)", 12.0, 95.0, 18.0, 15.0, 24.0, 16.0, 350, True),
    RuntimeProfile("Container (runc)", 0.0, 0.0, 38.0, 15.0, 8.0, 16.0, 310, False),
    RuntimeProfile("Unikernel (LibOS)", 6.0, 4.5, 0.0, 3.5, 4.0, 16.0, 0, True),
]


def simulate_serverless_burst(profile: RuntimeProfile, host_ram_mib: int = 16384, n_invocations: int = 200, seed: int = 42) -> Dict[str, object]:
    """Simulate a burst of serverless cold starts with realistic micro-jitter and density limit."""
    rng = random.Random(seed)
    latencies: List[float] = []
    for _ in range(n_invocations):
        jitter = rng.gauss(1.0, 0.06)
        lat = max(1.0, profile.total_boot_ms * jitter)
        latencies.append(lat)
    latencies.sort()
    p50 = latencies[int(0.50 * n_invocations)]
    p99 = latencies[int(0.99 * n_invocations)]
    max_density = int(host_ram_mib // profile.total_mem_mib)
    # Isolation score: hardware boundary (+50) + attack surface reduction (0..50)
    attack_surface_score = round(50.0 * (1.0 - min(profile.exposed_syscalls, 350) / 350.0), 1)
    isolation_score = (50.0 if profile.hw_isolation else 15.0) + attack_surface_score

    return {
        "runtime": profile.name,
        "vmm_ms": profile.vmm_firmware_ms,
        "kernel_ms": profile.kernel_init_ms,
        "userspace_ms": profile.userspace_init_ms,
        "app_ms": profile.app_start_ms,
        "p50_boot_ms": round(p50, 2),
        "p99_boot_ms": round(p99, 2),
        "mem_per_instance_mib": profile.total_mem_mib,
        "max_instances_16gb": max_density,
        "exposed_syscalls": profile.exposed_syscalls,
        "hw_isolation": profile.hw_isolation,
        "isolation_score": round(isolation_score, 1),
    }


def run_benchmarks() -> Dict[str, object]:
    rows = [simulate_serverless_burst(p, host_ram_mib=16384, n_invocations=200, seed=42) for p in PROFILES]
    return {"runtime_rows": rows}


def main() -> None:
    res = run_benchmarks()
    out_dir = Path(__file__).parent / "charts"

    grouped_bar_chart(
        title="Cold-Start Boot Latency (p50 vs. p99 ms) Across Isolation Runtimes",
        subtitle="Unikernel eliminates userspace & general-purpose OS init (~14 ms vs. 140 ms MicroVM, 2,095 ms VM)",
        categories=[r["runtime"] for r in res["runtime_rows"]],
        series=[
            ("p50 Boot (ms)", [r["p50_boot_ms"] for r in res["runtime_rows"]]),
            ("p99 Boot (ms)", [r["p99_boot_ms"] for r in res["runtime_rows"]]),
        ],
        y_label="Cold-Start Latency (ms)",
        out_path=out_dir / "boot_latency_comparison.svg",
    )

    grouped_bar_chart(
        title="Multi-Tenant Density (16 GiB Host) vs. Isolation Score",
        subtitle="Unikernels combine container-class density (819 instances) with hardware VT-x isolation",
        categories=[r["runtime"] for r in res["runtime_rows"]],
        series=[
            ("Max Instances (16 GiB)", [r["max_instances_16gb"] for r in res["runtime_rows"]]),
            ("Isolation Score (0-100)", [r["isolation_score"] for r in res["runtime_rows"]]),
        ],
        y_label="Instances / Score",
        out_path=out_dir / "density_vs_isolation.svg",
    )

    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
