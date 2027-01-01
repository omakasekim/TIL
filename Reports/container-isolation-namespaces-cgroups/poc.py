#!/usr/bin/env python3
"""Year 4 Module 16: Container Isolation — Linux Namespaces, cgroups v2 & seccomp-BPF.

Implements:
1. Namespace Isolation Manager: PID namespace translation (host PID <-> container PID 1),
   Mount namespace rootfs path confinement, and Network namespace loopback/veth isolation.
2. cgroups v2 Resource Controller:
   - CFS CPU bandwidth control (`cpu.max`: quota/period throttling) protecting
     latency-sensitive tenants from noisy neighbors.
   - Memory controller (`memory.high` throttling + `memory.max` OOM-killer).
3. seccomp-BPF syscall filter evaluator (default-deny allowlist blocking dangerous
   syscalls like `ptrace`, `mount`, `kexec_load`, `bpf`).
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


@dataclass
class CgroupV2:
    name: str
    cpu_quota_ms: int  # cpu.max quota per 100ms period
    cpu_period_ms: int = 100
    memory_high_mb: int = 256
    memory_max_mb: int = 512
    memory_used_mb: int = 0
    cpu_used_ms: int = 0
    period_used_ms: int = 0
    period_throttled: bool = False
    throttled_periods: int = 0
    oom_kills: int = 0

    def start_period(self) -> None:
        """Begin a new period: the whole quota is available again."""
        self.period_used_ms = 0
        self.period_throttled = False

    def try_consume_cpu(self, demand_ms: int) -> Tuple[int, bool]:
        """Grant up to remaining quota in current 100ms period; throttle excess."""
        remaining = self.cpu_quota_ms - self.period_used_ms
        granted = min(demand_ms, remaining)
        throttled = demand_ms > remaining
        self.cpu_used_ms += granted
        self.period_used_ms += granted
        if throttled and not self.period_throttled:
            self.throttled_periods += 1
            self.period_throttled = True
        return granted, throttled

    def allocate_memory(self, mb: int) -> str:
        projected = self.memory_used_mb + mb
        if projected > self.memory_max_mb:
            self.oom_kills += 1
            return "OOM_KILLED"
        self.memory_used_mb = projected
        if projected > self.memory_high_mb:
            return "THROTTLED_HIGH"
        return "OK"


@dataclass
class ContainerNamespace:
    cid: str
    rootfs: str
    veth_ip: str
    pid_map: Dict[int, int] = field(default_factory=dict)  # ns_pid -> host_pid
    next_ns_pid: int = 1

    def spawn_process(self, host_pid: int) -> int:
        ns_pid = self.next_ns_pid
        self.next_ns_pid += 1
        self.pid_map[ns_pid] = host_pid
        return ns_pid

    def can_signal(self, target_host_pid: int) -> bool:
        return target_host_pid in self.pid_map.values()

    def resolve_path(self, rel_path: str) -> Optional[str]:
        """Enforce pivot_root/chroot confinement within rootfs."""
        parts: List[str] = []
        for seg in rel_path.split("/"):
            if seg in ("", "."):
                continue
            if seg == "..":
                if not parts:
                    return None  # Attempted escape above container rootfs
                parts.pop()
            else:
                parts.append(seg)
        return self.rootfs.rstrip("/") + "/" + "/".join(parts)


class SeccompBPFFilter:
    """Default-deny seccomp-BPF syscall allowlist."""

    DEFAULT_ALLOWED: Set[str] = {
        "read", "write", "openat", "close", "fstat", "mmap", "munmap",
        "brk", "futex", "epoll_wait", "socket", "connect", "accept4", "exit_group",
    }

    def __init__(self, allowed: Optional[Set[str]] = None) -> None:
        self.allowed = set(allowed) if allowed is not None else set(self.DEFAULT_ALLOWED)

    def check(self, syscall: str) -> str:
        return "ALLOW" if syscall in self.allowed else "ERRNO_EPERM"


def simulate_noisy_neighbor(cgroups_enabled: bool, periods: int = 20) -> Dict[str, float]:
    """Compare latency-sensitive Web tenant vs. CPU-hog Batch tenant over 20x 100ms periods."""
    host_capacity_ms = 100  # 1 vCPU core = 100ms per 100ms period
    web_cg = CgroupV2("web", cpu_quota_ms=60, memory_high_mb=200, memory_max_mb=256)
    batch_cg = CgroupV2("batch", cpu_quota_ms=35, memory_high_mb=128, memory_max_mb=256)

    web_demand = 45
    batch_demand = 95  # Noisy neighbor tries to saturate 95% of CPU
    web_granted_total = 0
    batch_granted_total = 0
    web_sla_met = 0

    for _ in range(periods):
        if cgroups_enabled:
            batch_cg.start_period()
            web_cg.start_period()
            b_grant, _ = batch_cg.try_consume_cpu(batch_demand)
            w_grant, _ = web_cg.try_consume_cpu(min(web_demand, host_capacity_ms - b_grant))
        else:
            # Model of a host where batch has more runnable threads: CPU is split by demand
            total_demand = web_demand + batch_demand
            w_grant = int(round(host_capacity_ms * (web_demand / total_demand)))
            b_grant = host_capacity_ms - w_grant
        web_granted_total += w_grant
        batch_granted_total += b_grant
        if w_grant >= web_demand:
            web_sla_met += 1

    return {
        "web_avg_cpu_ms": round(web_granted_total / periods, 1),
        "batch_avg_cpu_ms": round(batch_granted_total / periods, 1),
        "web_sla_met_pct": round((web_sla_met / periods) * 100.0, 1),
        "batch_throttled_periods": float(batch_cg.throttled_periods),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    no_cg = simulate_noisy_neighbor(cgroups_enabled=False, periods=20)
    with_cg = simulate_noisy_neighbor(cgroups_enabled=True, periods=20)

    # Verify namespace, memory OOM, and seccomp-BPF isolation
    ns_a = ContainerNamespace("web-a", "/var/lib/containers/a", "10.0.0.2")
    ns_b = ContainerNamespace("batch-b", "/var/lib/containers/b", "10.0.0.3")
    p1 = ns_a.spawn_process(host_pid=4102)
    p2 = ns_b.spawn_process(host_pid=4109)
    assert p1 == 1 and p2 == 1
    assert not ns_a.can_signal(4109)
    assert ns_a.resolve_path("../../etc/shadow") is None

    mem_cg = CgroupV2("mem-test", cpu_quota_ms=50, memory_high_mb=128, memory_max_mb=256)
    mem_states = [mem_cg.allocate_memory(100), mem_cg.allocate_memory(80), mem_cg.allocate_memory(100)]
    assert mem_states == ["OK", "THROTTLED_HIGH", "OOM_KILLED"]

    sec = SeccompBPFFilter()
    sec_probes = ["read", "write", "epoll_wait", "ptrace", "mount", "kexec_load", "bpf"]
    sec_blocked = sum(1 for s in sec_probes if sec.check(s) != "ALLOW")

    grouped_bar_chart(
        title="Noisy-Neighbor CPU Isolation: Unconfined vs. cgroups v2 (cpu.max)",
        subtitle="Web tenant needs 45ms/100ms SLA while Batch demands 95ms; cgroups v2 caps Batch at 35ms",
        categories=["Unconfined Host", "cgroups v2 Enforced"],
        series=[
            ("Web Tenant CPU (ms)", [no_cg["web_avg_cpu_ms"], with_cg["web_avg_cpu_ms"]]),
            ("Batch Tenant CPU (ms)", [no_cg["batch_avg_cpu_ms"], with_cg["batch_avg_cpu_ms"]]),
        ],
        y_label="CPU Time Granted per 100ms Period (ms)",
        out_path=out_dir / "cgroups_cpu_isolation.svg",
    )

    bar_chart(
        title="Web Tenant SLA Attainment (%) Under Noisy-Neighbor Contention",
        subtitle="CFS bandwidth throttling restores 100% SLA attainment for co-located latency-critical containers",
        labels=["Unconfined (No cgroups)", "cgroups v2 (cpu.max)"],
        values=[no_cg["web_sla_met_pct"], with_cg["web_sla_met_pct"]],
        y_label="Periods Meeting 45ms SLA (%)",
        out_path=out_dir / "web_sla_attainment.svg",
        colors=["#f43f5e", "#34d399"],
    )

    return {
        "unconfined": no_cg,
        "cgroups_v2": with_cg,
        "memory_progression": mem_states,
        "seccomp_dangerous_blocked": sec_blocked,
        "seccomp_total_probes": len(sec_probes),
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
