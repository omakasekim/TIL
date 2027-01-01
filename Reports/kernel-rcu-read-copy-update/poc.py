#!/usr/bin/env python3
"""Masters-Y1 Module 06: Kernel RCU (Read-Copy-Update) & Quiescent-State Reclamation.

Models the cost of three kernel synchronization mechanisms, and runs an RCU
grace-period simulation. No real locks are timed:
1. Global Spinlock: mutual exclusion on every read and write.
2. Reader-Writer Lock (RWLock): shared reader counter causing cache-line bouncing
   across cores on every lock/unlock even under 100% read workloads.
3. Read-Copy-Update (RCU) with Quiescent-State-Based Reclamation (QSBR):
   lock-free readers with zero shared atomic writes, copy-update-publish writers,
   and grace-period deferred reclamation (`call_rcu` / `synchronize_rcu`).
"""

from __future__ import annotations

import json
import random
import sys
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Deque, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


@dataclass
class RouteNode:
    """Immutable-to-readers versioned routing entry."""
    version: int
    prefix: str
    next_hop: str
    retired_epoch: Optional[int] = None


@dataclass
class CoreState:
    core_id: int
    in_read_cs: bool = False
    last_qs_epoch: int = 0
    pinned_version: Optional[int] = None


@dataclass
class RCUSubsystem:
    """Epoch-based Quiescent-State RCU simulator."""
    num_cores: int
    global_epoch: int = 1
    current_ptr: RouteNode = field(default_factory=lambda: RouteNode(0, "10.0.0.0/8", "gw-0"))
    cores: List[CoreState] = field(default_factory=list)
    deferred_callbacks: Deque[Tuple[int, RouteNode]] = field(default_factory=deque)
    reclaimed_count: int = 0
    peak_deferred: int = 0
    grace_periods_completed: int = 0
    total_gp_wait_ticks: int = 0

    def __post_init__(self) -> None:
        if not self.cores:
            self.cores = [CoreState(core_id=i, last_qs_epoch=self.global_epoch) for i in range(self.num_cores)]

    def rcu_read_lock(self, core_id: int) -> RouteNode:
        core = self.cores[core_id]
        core.in_read_cs = True
        core.pinned_version = self.current_ptr.version
        return self.current_ptr

    def rcu_read_unlock(self, core_id: int) -> None:
        core = self.cores[core_id]
        core.in_read_cs = False
        core.pinned_version = None
        core.last_qs_epoch = self.global_epoch

    def report_quiescent_state(self, core_id: int) -> None:
        core = self.cores[core_id]
        if not core.in_read_cs:
            core.last_qs_epoch = self.global_epoch

    def rcu_update(self, next_hop: str) -> RouteNode:
        """Copy-Update-Publish: allocate new node, swap pointer, defer old node."""
        old_node = self.current_ptr
        new_node = RouteNode(
            version=old_node.version + 1,
            prefix=old_node.prefix,
            next_hop=next_hop,
        )
        # Atomic pointer publish (rcu_assign_pointer)
        self.current_ptr = new_node
        old_node.retired_epoch = self.global_epoch
        self.deferred_callbacks.append((self.global_epoch, old_node))
        if len(self.deferred_callbacks) > self.peak_deferred:
            self.peak_deferred = len(self.deferred_callbacks)
        self.global_epoch += 1
        return new_node

    def try_reclaim(self) -> int:
        """Reclaim retired nodes whose grace period has elapsed across all cores."""
        min_safe_epoch = min(
            (c.last_qs_epoch if not c.in_read_cs else c.last_qs_epoch - 1)
            for c in self.cores
        )
        reclaimed_now = 0
        while self.deferred_callbacks and self.deferred_callbacks[0][0] <= min_safe_epoch:
            retire_ep, node = self.deferred_callbacks.popleft()
            # Safety invariant: no active reader may hold a reference to a reclaimed node
            for c in self.cores:
                if c.in_read_cs and c.pinned_version == node.version:
                    raise RuntimeError(f"Use-after-free detected on core {c.core_id} for version {node.version}")
            self.reclaimed_count += 1
            self.grace_periods_completed += 1
            self.total_gp_wait_ticks += max(1, self.global_epoch - retire_ep)
            reclaimed_now += 1
        return reclaimed_now


def simulate_sync_cost(
    num_cores: int,
    read_ratio: float,
    ops: int = 8000,
    seed: int = 42,
) -> Dict[str, float]:
    """Model aggregate cycle cost per op for Spinlock, RWLock, and RCU.

    Cycle model grounded in multi-socket MESI coherence:
    - Local L1 read / rcu_read_lock: 4 cycles (zero bus traffic)
    - Shared atomic RMW (lock/unlock contention): scales with active cores
    - RCU writer copy + publish + deferred callback: 65 cycles (off reader path)
    """
    rng = random.Random(seed)
    spin_cycles = 0.0
    rw_cycles = 0.0
    rcu_cycles = 0.0

    # Cache-line coherence penalty scales with core count
    bus_bounce = 14.0 * (num_cores - 1)

    for _ in range(ops):
        is_read = rng.random() < read_ratio
        if is_read:
            # Spinlock serializes all readers on one cache line
            spin_cycles += 12.0 + 1.8 * bus_bounce
            # RWLock still atomically increments/decrements shared reader count
            rw_cycles += 10.0 + 0.85 * bus_bounce
            # RCU reader executes pure local load (preempt_disable / memory barrier)
            rcu_cycles += 4.0
        else:
            spin_cycles += 28.0 + 2.2 * bus_bounce
            rw_cycles += 42.0 + 1.9 * bus_bounce
            rcu_cycles += 65.0 + 0.25 * bus_bounce

    # Throughput in Mops/sec assuming 3.0 GHz effective parallel rate across cores
    def mops(total_cycles: float, serial_factor: float) -> float:
        effective_cycles = total_cycles / max(1.0, num_cores / serial_factor)
        return round((ops / effective_cycles) * 3000.0, 2)

    return {
        "spinlock_mops": mops(spin_cycles, num_cores),
        "rwlock_mops": mops(rw_cycles, 1.0 + 0.35 * num_cores),
        "rcu_mops": mops(rcu_cycles, 1.0 + (1.0 - read_ratio) * 0.4 * num_cores),
    }


def simulate_grace_period_dynamics(
    num_cores: int = 8,
    ticks: int = 400,
    write_prob: float = 0.15,
    seed: int = 7,
) -> Dict[str, float]:
    """Run an end-to-end QSBR RCU trace verifying zero use-after-free and measuring lag."""
    rng = random.Random(seed)
    rcu = RCUSubsystem(num_cores=num_cores)
    writes = 0
    reads = 0

    for t in range(ticks):
        for cid in range(num_cores):
            core = rcu.cores[cid]
            if core.in_read_cs:
                if rng.random() < 0.45:
                    rcu.rcu_read_unlock(cid)
            else:
                if rng.random() < 0.35:
                    rcu.rcu_read_lock(cid)
                    reads += 1
                else:
                    rcu.report_quiescent_state(cid)
        if rng.random() < write_prob:
            rcu.rcu_update(f"gw-{t}")
            writes += 1
        rcu.try_reclaim()

    # Final drain: exit all read critical sections and report quiescent state
    for cid in range(num_cores):
        if rcu.cores[cid].in_read_cs:
            rcu.rcu_read_unlock(cid)
        rcu.report_quiescent_state(cid)
    rcu.try_reclaim()

    avg_gp_epochs = round(
        rcu.total_gp_wait_ticks / max(1, rcu.grace_periods_completed), 2
    )
    return {
        "writes": float(writes),
        "reads": float(reads),
        "reclaimed": float(rcu.reclaimed_count),
        "pending_after_drain": float(len(rcu.deferred_callbacks)),
        "peak_deferred": float(rcu.peak_deferred),
        "avg_gp_epochs": avg_gp_epochs,
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    core_counts = [2, 4, 8, 16]
    spin_vals, rw_vals, rcu_vals = [], [], []
    scaling_table: Dict[str, Dict[str, float]] = {}

    for c in core_counts:
        res = simulate_sync_cost(num_cores=c, read_ratio=0.95, ops=8000, seed=42 + c)
        spin_vals.append(res["spinlock_mops"])
        rw_vals.append(res["rwlock_mops"])
        rcu_vals.append(res["rcu_mops"])
        scaling_table[f"{c}_cores"] = res

    grouped_bar_chart(
        title="Read-Mostly Throughput Scaling (95% Reads): Spinlock vs. RWLock vs. RCU",
        subtitle="Cycle-cost model, 2 to 16 cores: RCU readers never write to a shared cache line",
        categories=[f"{c} Cores" for c in core_counts],
        series=[
            ("Spinlock", spin_vals),
            ("RWLock", rw_vals),
            ("RCU (QSBR)", rcu_vals),
        ],
        y_label="Throughput (Mops/s)",
        out_path=out_dir / "rcu_read_scaling.svg",
    )

    write_probs = [0.05, 0.15, 0.30, 0.50]
    peaks, avg_gps = [], []
    gp_table: Dict[str, Dict[str, float]] = {}
    for wp in write_probs:
        dyn = simulate_grace_period_dynamics(num_cores=8, ticks=400, write_prob=wp, seed=19)
        peaks.append(dyn["peak_deferred"])
        avg_gps.append(dyn["avg_gp_epochs"])
        gp_table[f"wp_{int(wp * 100)}pct"] = dyn

    line_chart(
        title="RCU Grace-Period Reclamation Dynamics (8 Cores, 400 Ticks)",
        subtitle="Peak deferred callback backlog and average grace-period epoch span vs. write rate",
        x_labels=[f"{int(wp * 100)}% Write" for wp in write_probs],
        series=[
            ("Peak Deferred Nodes", peaks),
            ("Avg Grace Period (Epochs)", avg_gps),
        ],
        y_label="Count / Epochs",
        out_path=out_dir / "rcu_grace_period_reclamation.svg",
    )

    return {
        "throughput_scaling_95pct_read": scaling_table,
        "grace_period_dynamics": gp_table,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
