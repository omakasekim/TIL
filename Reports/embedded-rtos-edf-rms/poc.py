#!/usr/bin/env python3
"""Year 4 Module 14: Embedded RTOS — Rate Monotonic (RMS) vs. Earliest Deadline First (EDF).

Implements:
1. Periodic hard real-time task model (period T_i, WCET C_i, implicit deadline D_i = T_i).
2. Liu & Layland schedulability tests:
   - RMS sufficient bound: U <= n * (2^(1/n) - 1) (~0.693 as n -> inf)
   - Exact Response Time Analysis (RTA) fixed-point recurrence for RMS
   - EDF necessary & sufficient bound: U <= 1.0
3. Tick-accurate preemptive simulator for both RMS (static priority)
   and EDF (dynamic absolute-deadline priority), tracking deadline misses,
   context switches, and CPU utilization across task sets from U = 0.71 to U = 0.99.
"""

from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


@dataclass(frozen=True)
class PeriodicTask:
    tid: str
    period: int
    wcet: int


@dataclass
class Job:
    tid: str
    release: int
    deadline: int
    remaining: int
    period: int


def liu_layland_bound(n: int) -> float:
    return n * (2.0 ** (1.0 / n) - 1.0)


def rms_response_time_analysis(tasks: List[PeriodicTask]) -> Tuple[bool, Dict[str, int]]:
    """Exact fixed-point RTA for Rate Monotonic Scheduling (shorter period = higher priority)."""
    ordered = sorted(tasks, key=lambda t: t.period)
    resp: Dict[str, int] = {}
    schedulable = True
    for idx, task in enumerate(ordered):
        r = task.wcet
        while True:
            interference = sum(math.ceil(r / hp.period) * hp.wcet for hp in ordered[:idx])
            r_next = task.wcet + interference
            if r_next > task.period:
                schedulable = False
                resp[task.tid] = r_next
                break
            if r_next == r:
                resp[task.tid] = r
                break
            r = r_next
    return schedulable, resp


def simulate_rtos(tasks: List[PeriodicTask], policy: str, horizon: Optional[int] = None) -> Dict[str, object]:
    """Simulate preemptive RMS or EDF for `horizon` ticks, or for one hyperperiod if none is given."""
    hyper = 1
    for t in tasks:
        hyper = math.lcm(hyper, t.period)
    sim_len = hyper if horizon is None else horizon

    ready: List[Job] = []
    misses = 0
    completed = 0
    ctx_switches = 0
    last_tid: Optional[str] = None
    busy_ticks = 0

    for tick in range(sim_len):
        # Release new periodic jobs
        for t in tasks:
            if tick % t.period == 0:
                ready.append(Job(tid=t.tid, release=tick, deadline=tick + t.period, remaining=t.wcet, period=t.period))

        # Check for missed deadlines among unfinished jobs
        still_ready: List[Job] = []
        for j in ready:
            if tick >= j.deadline and j.remaining > 0:
                misses += 1
            else:
                still_ready.append(j)
        ready = still_ready

        if not ready:
            last_tid = None
            continue

        if policy == "rms":
            ready.sort(key=lambda j: (j.period, j.tid))
        elif policy == "edf":
            ready.sort(key=lambda j: (j.deadline, j.tid))
        else:
            raise ValueError(f"Unknown policy: {policy}")

        cur = ready[0]
        if last_tid is not None and last_tid != cur.tid:
            ctx_switches += 1
        last_tid = cur.tid

        cur.remaining -= 1
        busy_ticks += 1
        if cur.remaining == 0:
            ready.pop(0)
            completed += 1

    # Check jobs whose deadline lands exactly at sim_len
    for j in ready:
        if j.deadline <= sim_len and j.remaining > 0:
            misses += 1

    util = sum(t.wcet / t.period for t in tasks)
    return {
        "policy": policy,
        "utilization": round(util, 4),
        "hyperperiod": hyper,
        "simulated_ticks": sim_len,
        "completed_jobs": completed,
        "deadline_misses": misses,
        "context_switches": ctx_switches,
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Classic harmonic/non-harmonic task sets spanning U = 0.71 to 0.99
    scenarios: List[Tuple[str, List[PeriodicTask]]] = [
        ("U=0.71", [PeriodicTask("T1", 10, 2), PeriodicTask("T2", 15, 4), PeriodicTask("T3", 25, 6)]),
        ("U=0.81", [PeriodicTask("T1", 10, 3), PeriodicTask("T2", 15, 4), PeriodicTask("T3", 25, 6)]),
        ("U=0.90", [PeriodicTask("T1", 10, 3), PeriodicTask("T2", 14, 5), PeriodicTask("T3", 21, 5)]),
        ("U=0.96", [PeriodicTask("T1", 8, 3), PeriodicTask("T2", 12, 4), PeriodicTask("T3", 20, 5)]),
        ("U=0.99", [PeriodicTask("T1", 5, 2), PeriodicTask("T2", 7, 2), PeriodicTask("T3", 10, 3)]),
    ]

    labels: List[str] = []
    rms_misses: List[float] = []
    edf_misses: List[float] = []
    rms_ctx: List[float] = []
    edf_ctx: List[float] = []
    rows: List[Dict[str, object]] = []

    for name, tasks in scenarios:
        r_rms = simulate_rtos(tasks, "rms", horizon=240)
        r_edf = simulate_rtos(tasks, "edf", horizon=240)
        rta_ok, _ = rms_response_time_analysis(tasks)
        labels.append(f"U={r_rms['utilization']:.2f}")
        rms_misses.append(float(r_rms["deadline_misses"]))
        edf_misses.append(float(r_edf["deadline_misses"]))
        rms_ctx.append(float(r_rms["context_switches"]))
        edf_ctx.append(float(r_edf["context_switches"]))
        rows.append(
            {
                "scenario": name,
                "utilization": r_rms["utilization"],
                "rms_rta_schedulable": rta_ok,
                "rms_misses": r_rms["deadline_misses"],
                "edf_misses": r_edf["deadline_misses"],
                "rms_ctx_switches": r_rms["context_switches"],
                "edf_ctx_switches": r_edf["context_switches"],
            }
        )

    grouped_bar_chart(
        title="Hard Real-Time Deadline Misses: RMS vs. EDF (240-Tick Window)",
        subtitle="RMS misses deadlines above Liu & Layland / RTA limits; EDF stays 0-miss up to U=1.00",
        categories=labels,
        series=[
            ("RMS Deadline Misses", rms_misses),
            ("EDF Deadline Misses", edf_misses),
        ],
        y_label="Deadline Misses (0 = Schedulable)",
        out_path=out_dir / "rtos_deadline_misses.svg",
    )

    line_chart(
        title="Preemption Overhead (Context Switches) Across CPU Utilization",
        subtitle="EDF misses nothing at any load; it switches slightly less than RMS up to U=0.90 and more above it",
        x_labels=labels,
        series=[
            ("RMS Context Switches", rms_ctx),
            ("EDF Context Switches", edf_ctx),
        ],
        y_label="Context Switches / 240 Ticks",
        out_path=out_dir / "rtos_context_switches.svg",
    )

    return {"liu_layland_n3": round(liu_layland_bound(3), 4), "scenarios": rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
