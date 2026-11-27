#!/usr/bin/env python3
"""PoC: Linux v6.17-v7.2 CPU Mitigations Attack-Vector Grouping & Proxy Execution.

Demonstrates two kernel v6.17 architectural shifts:
1. Attack-vector-based `mitigations` policy resolver comparing legacy flag soup
   vs. 5 vector groups (user-to-user, user-to-kernel, guest-to-guest,
   guest-to-hypervisor, cross-thread) and measuring workload overhead profiles.
2. Discrete-event scheduler comparing Standard Priority Scheduling (suffers
   unbounded priority inversion), Priority Inheritance, and Proxy Execution
   (high-priority task donates its CPU execution context to the lock holder).
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Set

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


# ---------------------------------------------------------------------------
# Part 1: Attack-Vector CPU Mitigations Resolver (Linux v6.17+)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Mitigation:
    name: str
    legacy_flag: str
    vectors: Set[str]
    syscall_overhead_pct: float
    vmexit_overhead_pct: float


MITIGATIONS: List[Mitigation] = [
    Mitigation("PTI (Meltdown)", "pti=on", {"user-to-kernel"}, 4.8, 0.5),
    Mitigation("Spectre v2 (IBRS/Retpoline)", "spectre_v2=on", {"user-to-user", "user-to-kernel", "guest-to-host"}, 3.6, 2.4),
    Mitigation("L1TF (L1D Flush)", "l1tf=full", {"guest-to-host", "guest-to-guest", "cross-thread"}, 0.4, 6.2),
    Mitigation("MDS (VERW Clear)", "mds=full", {"user-to-kernel", "guest-to-host", "cross-thread"}, 2.1, 3.1),
    Mitigation("TSX Async Abort", "tsx_async_abort=full", {"user-to-kernel", "cross-thread"}, 1.3, 1.5),
    Mitigation("SRBDS / MMIO Stale Data", "mmio_stale_data=full", {"guest-to-host", "cross-thread"}, 0.7, 2.2),
    Mitigation("SMT Disable (nosmt)", "nosmt", {"cross-thread", "guest-to-guest"}, 14.0, 12.0),
]

ALL_VECTORS = {"user-to-user", "user-to-kernel", "guest-to-guest", "guest-to-host", "cross-thread"}


def resolve_mitigations(enabled_vectors: Set[str]) -> List[Mitigation]:
    """Select only mitigations required for the active threat vectors."""
    unknown = enabled_vectors - ALL_VECTORS
    if unknown:
        raise ValueError(f"Unknown attack vectors: {sorted(unknown)}")
    return [m for m in MITIGATIONS if m.vectors & enabled_vectors]


def compute_overhead(active: List[Mitigation], is_hypervisor: bool) -> float:
    """Compute combined percentage overhead for a given workload profile."""
    return round(
        sum(m.vmexit_overhead_pct if is_hypervisor else m.syscall_overhead_pct for m in active),
        2,
    )


# ---------------------------------------------------------------------------
# Part 2: Priority Inversion vs. Priority Inheritance vs. Proxy Execution
# ---------------------------------------------------------------------------

@dataclass
class Task:
    name: str
    base_prio: int  # higher number = higher priority
    arrival: int
    work_before_lock: int
    critical_section: int
    work_after_lock: int
    needs_lock: bool = False
    effective_prio: int = field(init=False)
    state: str = "NEW"  # NEW, READY, BLOCKED, DONE
    start_time: int | None = None
    finish_time: int | None = None
    blocked_ticks: int = 0
    proxy_donated_ticks: int = 0

    def __post_init__(self) -> None:
        self.effective_prio = self.base_prio


def simulate_scheduler(mode: str, mid_tasks_count: int = 4, mid_burst: int = 25) -> Dict[str, float]:
    """Simulate priority inversion under 'standard', 'pi', or 'proxy_exec'.

    Scenario:
    - t=0: Low-priority task L (prio 10) starts and acquires mutex M at t=2 (CS=12 ticks).
    - t=4: High-priority task H (prio 90) arrives, runs 1 tick, tries to acquire M at t=5 -> blocks on L.
    - t=6..: `mid_tasks_count` medium-priority CPU-bound tasks (prio 50) arrive and run `mid_burst` ticks each.
    """
    assert mode in {"standard", "pi", "proxy_exec"}
    tasks: List[Task] = [
        Task("L_holder", base_prio=10, arrival=0, work_before_lock=2, critical_section=12, work_after_lock=3, needs_lock=True),
        Task("H_realtime", base_prio=90, arrival=4, work_before_lock=1, critical_section=4, work_after_lock=2, needs_lock=True),
    ]
    for i in range(mid_tasks_count):
        tasks.append(
            Task(f"M_bg_{i}", base_prio=50, arrival=6 + i * 2, work_before_lock=mid_burst, critical_section=0, work_after_lock=0, needs_lock=False)
        )

    lock_owner: Task | None = None
    waiters: List[Task] = []
    t = 0
    max_ticks = 2000

    while any(task.state != "DONE" for task in tasks) and t < max_ticks:
        for task in tasks:
            if task.state == "NEW" and task.arrival <= t:
                task.state = "READY"

        # Reset effective priorities before policy calculation
        for task in tasks:
            task.effective_prio = task.base_prio

        # Priority Inheritance: boost lock owner priority to max(waiters)
        if mode == "pi" and lock_owner is not None and waiters:
            lock_owner.effective_prio = max(lock_owner.base_prio, max(w.effective_prio for w in waiters))

        # Select next runnable task
        if mode == "proxy_exec":
            # Proxy Execution: scheduler picks highest-priority task INCLUDING blocked tasks
            # whose lock owner is runnable; if picked task is blocked, it donates CPU to owner!
            candidates = [
                task for task in tasks
                if task.state == "READY" or (task.state == "BLOCKED" and lock_owner is not None and lock_owner.state == "READY")
            ]
            chosen = max(candidates, key=lambda x: (x.effective_prio, -x.arrival))
            if chosen.state == "BLOCKED":
                assert lock_owner is not None
                chosen.proxy_donated_ticks += 1
                chosen.blocked_ticks += 1
                runner = lock_owner
            else:
                runner = chosen
        else:
            ready = [task for task in tasks if task.state == "READY"]
            runner = max(ready, key=lambda x: (x.effective_prio, -x.arrival))
            for w in waiters:
                w.blocked_ticks += 1

        if runner.start_time is None:
            runner.start_time = t

        # Advance 1 tick on runner
        if runner.work_before_lock > 0:
            runner.work_before_lock -= 1
            if runner.work_before_lock == 0 and runner.needs_lock:
                if lock_owner is None:
                    lock_owner = runner
                else:
                    runner.state = "BLOCKED"
                    waiters.append(runner)
            elif runner.work_before_lock == 0 and not runner.needs_lock:
                runner.state = "DONE"
                runner.finish_time = t + 1
        elif runner.critical_section > 0:
            assert lock_owner is runner
            runner.critical_section -= 1
            if runner.critical_section == 0:
                # Release lock and wake highest-priority waiter
                lock_owner = None
                if waiters:
                    waiters.sort(key=lambda w: w.base_prio, reverse=True)
                    woken = waiters.pop(0)
                    woken.state = "READY"
                    lock_owner = woken
        elif runner.work_after_lock > 0:
            runner.work_after_lock -= 1
            if runner.work_after_lock == 0:
                runner.state = "DONE"
                runner.finish_time = t + 1

        t += 1

    h_task = next(x for x in tasks if x.name == "H_realtime")
    l_task = next(x for x in tasks if x.name == "L_holder")
    assert h_task.finish_time is not None and l_task.finish_time is not None
    return {
        "mode": mode,
        "high_prio_response_ticks": float(h_task.finish_time - h_task.arrival),
        "high_prio_blocked_ticks": float(h_task.blocked_ticks),
        "proxy_donated_ticks": float(h_task.proxy_donated_ticks),
        "total_makespan_ticks": float(t),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    profiles = {
        "All On (Legacy)": ALL_VECTORS,
        "Cloud Hypervisor": {"user-to-kernel", "guest-to-host", "guest-to-guest", "cross-thread"},
        "Dedicated App Server": {"user-to-user", "user-to-kernel"},
        "Single-Tenant Baremetal": {"user-to-kernel"},
        "All Off (Unsafe)": set(),
    }
    mit_results = {}
    labels = []
    sys_overheads = []
    vm_overheads = []
    for name, vecs in profiles.items():
        active = resolve_mitigations(vecs)
        sys_ov = compute_overhead(active, is_hypervisor=False)
        vm_ov = compute_overhead(active, is_hypervisor=True)
        mit_results[name] = {
            "enabled_count": len(active),
            "syscall_overhead_pct": sys_ov,
            "vmexit_overhead_pct": vm_ov,
        }
        labels.append(name.replace(" ", "\n").split("\n")[0] if len(name) > 16 else name)
        sys_overheads.append(sys_ov)
        vm_overheads.append(vm_ov)

    grouped_bar_chart(
        title="Linux v6.17 Attack-Vector Mitigation Overhead by Deployment Profile",
        subtitle="Selective vector grouping avoids paying hypervisor/SMT penalties on non-virtualized servers",
        categories=["All On", "Hypervisor", "App Server", "Single-Tenant", "All Off"],
        series=[
            ("Syscall Overhead (%)", sys_overheads),
            ("VM-Exit Overhead (%)", vm_overheads),
        ],
        y_label="Estimated Overhead (%)",
        out_path=out_dir / "mitigations_overhead.svg",
    )

    mid_counts = [1, 2, 4, 8]
    std_lat, pi_lat, proxy_lat = [], [], []
    sched_results = {}
    for mc in mid_counts:
        r_std = simulate_scheduler("standard", mid_tasks_count=mc, mid_burst=25)
        r_pi = simulate_scheduler("pi", mid_tasks_count=mc, mid_burst=25)
        r_px = simulate_scheduler("proxy_exec", mid_tasks_count=mc, mid_burst=25)
        std_lat.append(r_std["high_prio_response_ticks"])
        pi_lat.append(r_pi["high_prio_response_ticks"])
        proxy_lat.append(r_px["high_prio_response_ticks"])
        sched_results[f"mid_{mc}"] = {"standard": r_std, "pi": r_pi, "proxy_exec": r_px}

    grouped_bar_chart(
        title="Priority Inversion Latency: Standard vs. Priority Inheritance vs. Proxy Execution",
        subtitle="High-priority task completion ticks as medium-priority background interference scales (burst=25)",
        categories=[f"{mc} Mid Tasks" for mc in mid_counts],
        series=[
            ("Standard (Inversion)", std_lat),
            ("Priority Inheritance", pi_lat),
            ("Proxy Execution (v6.17)", proxy_lat),
        ],
        y_label="High-Priority Response (ticks)",
        out_path=out_dir / "proxy_execution_latency.svg",
    )

    bar_chart(
        title="High-Priority Wait Breakdown (4 Medium-Priority Contenders)",
        subtitle="Proxy Execution eliminates unbounded medium-priority interference without PREEMPT_RT",
        labels=["Standard", "Priority Inherit", "Proxy Execution"],
        values=[
            sched_results["mid_4"]["standard"]["high_prio_response_ticks"],
            sched_results["mid_4"]["pi"]["high_prio_response_ticks"],
            sched_results["mid_4"]["proxy_exec"]["high_prio_response_ticks"],
        ],
        y_label="Completion Time (ticks)",
        out_path=out_dir / "proxy_exec_4mid.svg",
        colors=["#f43f5e", "#f59e0b", "#34d399"],
    )

    return {"mitigations": mit_results, "scheduler": sched_results}


if __name__ == "__main__":
    results = run_benchmark_and_charts()
    print(json.dumps(results, indent=2))
