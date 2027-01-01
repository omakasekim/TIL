#!/usr/bin/env python3
"""Linux sched_ext (eBPF Extensible Scheduler): Tail Latency & Workload-Aware Dispatch.

Implements from scratch using only Python's standard library:
1. Multi-core discrete-event CPU scheduler simulator modeling Linux `sched_ext`
   Dispatch Queues (DSQs): one global shared DSQ, cache-affinity migration penalties,
   and slice preemption.
2. Three scheduling policies:
   - `scx_simple` (Global FIFO DSQ): simple work-conserving FIFO dispatch; suffers
     head-of-line blocking when batch jobs hog cores.
   - `EEVDF` (Earliest Eligible Virtual Deadline First): fair virtual-time
     accounting with eligibility check and slice-weighted virtual deadlines.
   - `scx_lavd` (Latency-Criticality-Aware Virtual Deadline): shortens the virtual
     deadline of tasks marked latency-critical and prefers a task that last ran on the
     idle core. The mark is given by the workload, not inferred from wait/run ratios.
3. Evaluates p50, p95, p99 tail latency for latency-critical RPC tasks under
   mixed RPC + CPU-bound batch workloads across 50% to 92% cluster utilization.
"""

from __future__ import annotations

import heapq
import json
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart

MIGRATION_PENALTY_US = 18.0
SLICE_US = 400.0
AFFINITY_BONUS_US = 15.0


@dataclass
class TaskSpec:
    task_id: int
    arrival_us: float
    service_us: float
    is_latency_critical: bool
    preferred_cpu: int
    weight: float = 1.0


@dataclass
class SchedResult:
    policy: str
    utilization: float
    lc_p50_us: float
    lc_p95_us: float
    lc_p99_us: float
    batch_avg_us: float
    migrations: int
    completed: int


def generate_mixed_workload(
    num_cpus: int,
    utilization: float,
    num_tasks: int = 1200,
    seed: int = 2026,
) -> List[TaskSpec]:
    """Generate a mixed stream of short RPC tasks (70%) and heavy batch jobs (30%)."""
    rng = random.Random(seed + int(utilization * 1000))
    # Expected service time: 0.70 * 120 us + 0.30 * 2400 us = 804 us
    mean_service = 0.70 * 120.0 + 0.30 * 2400.0
    arrival_rate = (utilization * num_cpus) / mean_service  # tasks per us

    tasks: List[TaskSpec] = []
    now = 0.0
    for tid in range(num_tasks):
        now += rng.expovariate(arrival_rate)
        is_lc = rng.random() < 0.70
        if is_lc:
            svc = max(25.0, rng.gauss(120.0, 30.0))
            weight = 1.0
        else:
            svc = max(600.0, rng.expovariate(1.0 / 2400.0))
            weight = 1.0
        tasks.append(
            TaskSpec(
                task_id=tid,
                arrival_us=now,
                service_us=svc,
                is_latency_critical=is_lc,
                preferred_cpu=tid % num_cpus,
                weight=weight,
            )
        )
    return tasks


def percentile(sorted_vals: List[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, int(round(p * (len(sorted_vals) - 1))))
    return sorted_vals[idx]


def pick_next(
    ready_q: List[Tuple[float, int, int]],
    policy: str,
    cpu: int,
    last_cpu: Dict[int, int],
    vruntime: Dict[int, float],
    weights: Dict[int, float],
) -> Tuple[float, int, int]:
    """Entry (priority, sequence, task_id) of the DSQ heap that `cpu` should run next."""
    if policy == "eevdf":
        # Earliest deadline among eligible tasks: those at or below the weighted mean vruntime
        total_w = sum(weights[tid] for _, _, tid in ready_q)
        mean_v = sum(vruntime[tid] * weights[tid] for _, _, tid in ready_q) / total_w
        return min(e for e in ready_q if vruntime[e[2]] <= mean_v + 1e-6)
    if policy == "scx_lavd":
        # Prefer a cache-affine task among the 4 earliest deadlines in the DSQ
        return min(
            heapq.nsmallest(4, ready_q),
            key=lambda e: e[0] - (AFFINITY_BONUS_US if last_cpu[e[2]] == cpu else 0.0),
        )
    return ready_q[0]


def simulate_scheduler(
    tasks: List[TaskSpec],
    num_cpus: int,
    policy: str,
) -> SchedResult:
    """Discrete-event simulation of multi-core scheduling under scx_simple, EEVDF, or scx_lavd."""
    assert policy in {"scx_simple", "eevdf", "scx_lavd"}

    # Runtime state per task
    remaining: Dict[int, float] = {t.task_id: t.service_us for t in tasks}
    spec_by_id: Dict[int, TaskSpec] = {t.task_id: t for t in tasks}
    vruntime: Dict[int, float] = {}
    last_cpu: Dict[int, int] = {t.task_id: t.preferred_cpu for t in tasks}
    completion_us: Dict[int, float] = {}

    cpu_free_at = [0.0] * num_cpus
    # Global DSQ heap entries: (priority_key, enqueue_seq, task_id)
    ready_q: List[Tuple[float, int, int]] = []
    # Event heap: (time_us, event_type, id)  event_type: 0=ARRIVAL, 1=SLICE_DONE
    events: List[Tuple[float, int, int]] = [(t.arrival_us, 0, t.task_id) for t in tasks]
    heapq.heapify(events)

    seq = 0
    migrations = 0
    min_vruntime = 0.0
    cpu_running: List[int] = [-1] * num_cpus

    def enqueue_task(tid: int, now: float) -> None:
        nonlocal seq
        t = spec_by_id[tid]
        if tid not in vruntime:
            vruntime[tid] = min_vruntime
        if policy == "scx_simple":
            # Global FIFO by arrival/requeue sequence
            prio = float(seq)
        elif policy == "eevdf":
            # Virtual deadline = vruntime + slice / weight
            slice_req = min(remaining[tid], SLICE_US)
            prio = vruntime[tid] + slice_req / t.weight
        else:
            # scx_lavd: Latency-criticality aware virtual deadline
            # Short burst tasks get boosted criticality (compressed virtual deadline)
            lat_crit = 0.15 if t.is_latency_critical else 2.5
            prio = vruntime[tid] + min(remaining[tid], SLICE_US) * lat_crit
        heapq.heappush(ready_q, (prio, seq, tid))
        seq += 1

    def dispatch_idle_cpus(now: float) -> None:
        nonlocal migrations, min_vruntime
        for cpu in range(num_cpus):
            if cpu_running[cpu] != -1 or not ready_q:
                continue
            weights = {e[2]: spec_by_id[e[2]].weight for e in ready_q}
            chosen = pick_next(ready_q, policy, cpu, last_cpu, vruntime, weights)
            ready_q.remove(chosen)
            heapq.heapify(ready_q)
            tid = chosen[2]

            mig_cost = 0.0
            if last_cpu[tid] != cpu:
                migrations += 1
                mig_cost = MIGRATION_PENALTY_US
            last_cpu[tid] = cpu

            # Quantum: scx_simple runs non-preemptively; EEVDF/LAVD time-slice
            if policy == "scx_simple":
                run_us = remaining[tid]
            else:
                run_us = min(remaining[tid], SLICE_US)

            remaining[tid] -= run_us
            vruntime[tid] += run_us / spec_by_id[tid].weight
            min_vruntime = max(min_vruntime, vruntime[tid] - SLICE_US)
            cpu_running[cpu] = tid
            finish = now + run_us + mig_cost
            cpu_free_at[cpu] = finish
            heapq.heappush(events, (finish, 1, cpu))

    while events:
        now, etype, eid = heapq.heappop(events)
        if etype == 0:
            enqueue_task(eid, now)
        else:
            cpu = eid
            tid = cpu_running[cpu]
            cpu_running[cpu] = -1
            if remaining[tid] <= 1e-9:
                completion_us[tid] = now
            else:
                enqueue_task(tid, now)
        dispatch_idle_cpus(now)

    lc_lats = sorted(
        completion_us[t.task_id] - t.arrival_us for t in tasks if t.is_latency_critical
    )
    batch_lats = [
        completion_us[t.task_id] - t.arrival_us for t in tasks if not t.is_latency_critical
    ]
    return SchedResult(
        policy=policy,
        utilization=0.0,
        lc_p50_us=round(percentile(lc_lats, 0.50), 1),
        lc_p95_us=round(percentile(lc_lats, 0.95), 1),
        lc_p99_us=round(percentile(lc_lats, 0.99), 1),
        batch_avg_us=round(sum(batch_lats) / max(len(batch_lats), 1), 1),
        migrations=migrations,
        completed=len(completion_us),
    )


def run_benchmarks() -> Dict[str, object]:
    t0 = time.perf_counter()
    num_cpus = 4
    utils = [0.50, 0.70, 0.85, 0.92]
    policies = ["scx_simple", "eevdf", "scx_lavd"]

    sweep: List[Dict[str, object]] = []
    high_load_detail: Dict[str, Dict[str, float]] = {}

    for u in utils:
        tasks = generate_mixed_workload(num_cpus=num_cpus, utilization=u, num_tasks=1200, seed=2026)
        row: Dict[str, object] = {"utilization_pct": int(u * 100)}
        for pol in policies:
            res = simulate_scheduler(tasks, num_cpus=num_cpus, policy=pol)
            row[pol] = {
                "p50_us": res.lc_p50_us,
                "p95_us": res.lc_p95_us,
                "p99_us": res.lc_p99_us,
                "batch_avg_us": res.batch_avg_us,
                "migrations": res.migrations,
            }
            if u == 0.92:
                high_load_detail[pol] = {
                    "p50_us": res.lc_p50_us,
                    "p95_us": res.lc_p95_us,
                    "p99_us": res.lc_p99_us,
                }
        sweep.append(row)

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="RPC p99 Tail Latency vs. Cluster Utilization (4 Cores, Mixed Workload)",
        subtitle="scx_lavd eliminates batch head-of-line blocking under high utilization",
        x_labels=[f"{r['utilization_pct']}% Load" for r in sweep],
        series=[
            ("scx_simple (FIFO)", [float(r["scx_simple"]["p99_us"]) for r in sweep]),
            ("EEVDF (Fair)", [float(r["eevdf"]["p99_us"]) for r in sweep]),
            ("scx_lavd (BPF)", [float(r["scx_lavd"]["p99_us"]) for r in sweep]),
        ],
        y_label="RPC p99 Latency (us)",
        out_path=charts_dir / "sched_ext_tail_latency.svg",
    )

    grouped_bar_chart(
        title="Latency-Critical RPC Percentiles at 92% Cluster Utilization",
        subtitle="p50, p95, and p99 turnaround time across eBPF sched_ext policies",
        categories=["p50", "p95", "p99"],
        series=[
            ("scx_simple", [high_load_detail["scx_simple"]["p50_us"], high_load_detail["scx_simple"]["p95_us"], high_load_detail["scx_simple"]["p99_us"]]),
            ("EEVDF", [high_load_detail["eevdf"]["p50_us"], high_load_detail["eevdf"]["p95_us"], high_load_detail["eevdf"]["p99_us"]]),
            ("scx_lavd", [high_load_detail["scx_lavd"]["p50_us"], high_load_detail["scx_lavd"]["p95_us"], high_load_detail["scx_lavd"]["p99_us"]]),
        ],
        y_label="Latency (us)",
        out_path=charts_dir / "sched_ext_latency_percentiles.svg",
    )

    return {
        "runtime_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "utilization_sweep": sweep,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
