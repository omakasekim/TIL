#!/usr/bin/env python3
"""Year 3-4 Module 01: OS CPU Scheduling (CFS vs. MLFQ vs. RR) & Lock Synchronization.

Implements:
1. Completely Fair Scheduler (CFS vruntime min-heap with nice weights),
   3-Level MLFQ (with periodic priority boost), and Round-Robin on a mixed
   interactive + CPU-bound workload, measuring interactive response time,
   average turnaround, and Jain's Fairness Index.
2. Multi-threaded Lock Contention Microbenchmark: Naive Spinlock vs.
   Exponential-Backoff Spinlock vs. OS Mutex (futex-style sleep). The holder sleeps
   inside the critical section, so the other threads really find the lock taken.
"""

from __future__ import annotations

import heapq
import json
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart


@dataclass
class Proc:
    pid: int
    kind: str  # "interactive" or "cpu"
    arrival: int
    burst: int
    weight: float = 1024.0
    remaining: int = 0
    vruntime: float = 0.0
    first_run: int | None = None
    finish: int | None = None
    mlfq_level: int = 0
    slice_used: int = 0

    def __post_init__(self) -> None:
        self.remaining = self.burst


def _make_workload() -> List[Proc]:
    procs: List[Proc] = []
    # 6 CPU-bound jobs arriving early
    for i in range(6):
        procs.append(Proc(pid=i, kind="cpu", arrival=0, burst=60, weight=1024.0))
    # 6 short interactive jobs arriving staggered
    for i in range(6):
        procs.append(Proc(pid=10 + i, kind="interactive", arrival=5 + i * 12, burst=6, weight=2048.0))
    return procs


def jain_fairness(values: List[float]) -> float:
    s = sum(values)
    sq = sum(v * v for v in values)
    return 1.0 if sq == 0 else (s * s) / (len(values) * sq)


def simulate_rr(quantum: int = 8) -> Dict[str, float]:
    procs = _make_workload()
    q: deque[Proc] = deque()
    t = 0
    added = set()
    while any(p.remaining > 0 for p in procs):
        for p in procs:
            if p.pid not in added and p.arrival <= t:
                q.append(p)
                added.add(p.pid)
        if not q:
            t += 1
            continue
        cur = q.popleft()
        if cur.first_run is None:
            cur.first_run = t
        step = min(quantum, cur.remaining)
        cur.remaining -= step
        t += step
        for p in procs:
            if p.pid not in added and p.arrival <= t:
                q.append(p)
                added.add(p.pid)
        if cur.remaining > 0:
            q.append(cur)
        else:
            cur.finish = t
    return _summarize("round_robin", procs)


def simulate_mlfq() -> Dict[str, float]:
    procs = _make_workload()
    quanta = [2, 6, 16]
    queues: List[deque[Proc]] = [deque(), deque(), deque()]
    t = 0
    added = set()
    last_boost = 0
    while any(p.remaining > 0 for p in procs):
        if t - last_boost >= 80:
            for lvl in (1, 2):
                while queues[lvl]:
                    p = queues[lvl].popleft()
                    p.mlfq_level = 0
                    p.slice_used = 0
                    queues[0].append(p)
            last_boost = t
        for p in procs:
            if p.pid not in added and p.arrival <= t:
                queues[0].append(p)
                added.add(p.pid)
        lvl = next((i for i in range(3) if queues[i]), None)
        if lvl is None:
            t += 1
            continue
        cur = queues[lvl].popleft()
        if cur.first_run is None:
            cur.first_run = t
        cur.remaining -= 1
        cur.slice_used += 1
        t += 1
        if cur.remaining == 0:
            cur.finish = t
        elif cur.slice_used >= quanta[lvl]:
            cur.mlfq_level = min(2, lvl + 1)
            cur.slice_used = 0
            queues[cur.mlfq_level].append(cur)
        else:
            queues[lvl].appendleft(cur)
    return _summarize("mlfq", procs)


def simulate_cfs() -> Dict[str, float]:
    procs = _make_workload()
    heap: List[Tuple[float, int, Proc]] = []
    t = 0
    added = set()
    min_vruntime = 0.0
    while any(p.remaining > 0 for p in procs):
        for p in procs:
            if p.pid not in added and p.arrival <= t:
                p.vruntime = min_vruntime
                heapq.heappush(heap, (p.vruntime, p.pid, p))
                added.add(p.pid)
        if not heap:
            t += 1
            continue
        _, _, cur = heapq.heappop(heap)
        if cur.first_run is None:
            cur.first_run = t
        cur.remaining -= 1
        cur.vruntime += 1024.0 / cur.weight
        t += 1
        if cur.remaining == 0:
            cur.finish = t
        else:
            heapq.heappush(heap, (cur.vruntime, cur.pid, cur))
        if heap:
            min_vruntime = max(min_vruntime, heap[0][0])
    return _summarize("cfs", procs)


def _summarize(name: str, procs: List[Proc]) -> Dict[str, float]:
    inter_resp = [float((p.first_run or 0) - p.arrival) for p in procs if p.kind == "interactive"]
    inter_turn = [float((p.finish or 0) - p.arrival) for p in procs if p.kind == "interactive"]
    all_turn = [float((p.finish or 0) - p.arrival) for p in procs]
    cpu_rates = [p.burst / max(float((p.finish or 1) - p.arrival), 1.0) for p in procs if p.kind == "cpu"]
    return {
        "policy": name,
        "interactive_avg_response": round(sum(inter_resp) / len(inter_resp), 2),
        "interactive_avg_turnaround": round(sum(inter_turn) / len(inter_turn), 2),
        "overall_avg_turnaround": round(sum(all_turn) / len(all_turn), 2),
        "cpu_jain_fairness": round(jain_fairness(cpu_rates), 4),
    }


def bench_locks(threads: int = 4, iters_per_thread: int = 25, hold_s: float = 0.0002) -> Dict[str, Dict[str, float]]:
    """Compare busy-spin vs. exponential-backoff spin vs. blocking mutex under contention.

    Each critical section reads the counter, sleeps for `hold_s` and writes the counter back.
    The sleep releases the GIL while the lock is held. Returns, per lock, the elapsed time,
    the CPU time of the process and how many acquire attempts found the lock taken.
    """
    results: Dict[str, Dict[str, float]] = {}
    for mode in ("naive_spin", "backoff_spin", "blocking_mutex"):
        raw_lock = threading.Lock()
        counter = [0]
        failed = [0] * threads
        ready = threading.Barrier(threads)  # no thread is done before the last one has started

        def worker(tid: int) -> None:
            ready.wait()
            for _ in range(iters_per_thread):
                if mode == "blocking_mutex":
                    if not raw_lock.acquire(blocking=False):
                        failed[tid] += 1
                        raw_lock.acquire()
                elif mode == "naive_spin":
                    while not raw_lock.acquire(blocking=False):
                        failed[tid] += 1
                else:
                    delay = 0.000001
                    while not raw_lock.acquire(blocking=False):
                        failed[tid] += 1
                        time.sleep(delay)
                        delay = min(delay * 2.0, 0.0002)
                seen = counter[0]
                time.sleep(hold_s)
                counter[0] = seen + 1
                raw_lock.release()

        ts = [threading.Thread(target=worker, args=(tid,)) for tid in range(threads)]
        cpu0 = time.process_time()
        t0 = time.perf_counter()
        for th in ts:
            th.start()
        for th in ts:
            th.join()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        cpu_ms = (time.process_time() - cpu0) * 1000.0
        assert counter[0] == threads * iters_per_thread
        results[mode] = {
            "elapsed_ms": round(elapsed_ms, 2),
            "cpu_ms": round(cpu_ms, 2),
            "failed_attempts": float(sum(failed)),
        }
    return results


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    r_rr = simulate_rr(quantum=8)
    r_mlfq = simulate_mlfq()
    r_cfs = simulate_cfs()
    locks = bench_locks(threads=4, iters_per_thread=25)
    modes = ["naive_spin", "backoff_spin", "blocking_mutex"]

    grouped_bar_chart(
        title="CPU Scheduler Comparison: Interactive Response & Turnaround",
        subtitle="6 CPU-bound + 6 staggered interactive jobs: MLFQ & CFS slash interactive latency vs. RR",
        categories=["Round-Robin (q=8)", "MLFQ (3-Level)", "CFS (vruntime)"],
        series=[
            ("Interactive Response (ticks)", [r_rr["interactive_avg_response"], r_mlfq["interactive_avg_response"], r_cfs["interactive_avg_response"]]),
            ("Interactive Turnaround (ticks)", [r_rr["interactive_avg_turnaround"], r_mlfq["interactive_avg_turnaround"], r_cfs["interactive_avg_turnaround"]]),
        ],
        y_label="Ticks (lower is better)",
        out_path=out_dir / "scheduler_fairness_latency.svg",
    )

    grouped_bar_chart(
        title="4-Thread Lock Contention (100 Critical Sections, 0.2 ms Each)",
        subtitle="CPython threads: spinning burns CPU, and holds the GIL that the lock holder needs to finish",
        categories=["Naive Spinlock", "Backoff Spinlock", "Blocking Mutex"],
        series=[
            ("Elapsed Time (ms)", [locks[m]["elapsed_ms"] for m in modes]),
            ("CPU Time (ms)", [locks[m]["cpu_ms"] for m in modes]),
        ],
        y_label="Milliseconds (lower is better)",
        out_path=out_dir / "lock_contention_throughput.svg",
    )

    return {"schedulers": {"rr": r_rr, "mlfq": r_mlfq, "cfs": r_cfs}, "locks": locks}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
