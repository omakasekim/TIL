#!/usr/bin/env python3
"""Concurrency Primitives: Mesa Monitor, Fair Read-Write Lock & Reusable Phase Barrier.

Implements:
1. Mesa-Style Monitor Bounded Buffer using threading.Condition with while-loop predicate re-check.
2. Writer-Preferring Read-Write Lock vs. Coarse Mutex under read-heavy and mixed workloads.
3. Sense-Reversing Reusable Barrier synchronizing N worker threads across K parallel phases.
"""

from __future__ import annotations

import json
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Deque, Dict, List

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


class MonitorBoundedBuffer:
    """Mesa-semantics monitor protecting a fixed-capacity FIFO ring buffer."""

    def __init__(self, capacity: int = 16) -> None:
        self.capacity = capacity
        self._buf: Deque[Any] = deque()
        self._lock = threading.Lock()
        self._not_full = threading.Condition(self._lock)
        self._not_empty = threading.Condition(self._lock)

    def put(self, item: Any) -> None:
        with self._not_full:
            while len(self._buf) >= self.capacity:
                self._not_full.wait()
            self._buf.append(item)
            self._not_empty.notify()

    def get(self) -> Any:
        with self._not_empty:
            while not self._buf:
                self._not_empty.wait()
            item = self._buf.popleft()
            self._not_full.notify()
            return item


class WriterPreferringRWLock:
    """Read-Write Lock that prevents writer starvation by blocking new readers when writers wait."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._readers = 0
        self._writers_waiting = 0
        self._writer_active = False

    def acquire_read(self) -> None:
        with self._cond:
            while self._writer_active or self._writers_waiting > 0:
                self._cond.wait()
            self._readers += 1

    def release_read(self) -> None:
        with self._cond:
            self._readers -= 1
            if self._readers == 0:
                self._cond.notify_all()

    def acquire_write(self) -> None:
        with self._cond:
            self._writers_waiting += 1
            try:
                while self._writer_active or self._readers > 0:
                    self._cond.wait()
                self._writer_active = True
            finally:
                self._writers_waiting -= 1

    def release_write(self) -> None:
        with self._cond:
            self._writer_active = False
            self._cond.notify_all()


class ReusableBarrier:
    """Two-phase sense-reversing barrier for N threads across arbitrary rounds."""

    def __init__(self, parties: int) -> None:
        self.parties = parties
        self._count = 0
        self._generation = 0
        self._cond = threading.Condition(threading.Lock())

    def wait(self) -> int:
        with self._cond:
            gen = self._generation
            self._count += 1
            arrival_idx = self._count - 1
            if self._count == self.parties:
                self._count = 0
                self._generation += 1
                self._cond.notify_all()
            else:
                while gen == self._generation:
                    self._cond.wait()
            return arrival_idx


def bench_rwlock_vs_mutex(read_ratio: float, ops_per_thread: int = 1200, n_threads: int = 4) -> Dict[str, float]:
    """Compare RWLock vs Mutex under a given read/write mix."""
    out: Dict[str, float] = {}
    for mode in ("mutex", "rwlock"):
        mtx = threading.Lock()
        rw = WriterPreferringRWLock()
        shared = [0]

        def worker(tid: int) -> None:
            for i in range(ops_per_thread):
                is_read = ((i + tid) % 100) < int(read_ratio * 100)
                if mode == "mutex":
                    with mtx:
                        if is_read:
                            _ = shared[0]
                        else:
                            shared[0] += 1
                else:
                    if is_read:
                        rw.acquire_read()
                        try:
                            _ = shared[0]
                        finally:
                            rw.release_read()
                    else:
                        rw.acquire_write()
                        try:
                            shared[0] += 1
                        finally:
                            rw.release_write()

        threads = [threading.Thread(target=worker, args=(t,)) for t in range(n_threads)]
        t0 = time.perf_counter()
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        out[mode] = round((time.perf_counter() - t0) * 1000.0, 2)
    return out


def bench_monitor_and_barrier(items: int = 1500, phases: int = 60, workers: int = 4) -> Dict[str, float]:
    buf = MonitorBoundedBuffer(capacity=16)
    consumed: List[int] = []

    def producer() -> None:
        for i in range(items):
            buf.put(i)

    def consumer() -> None:
        for _ in range(items):
            consumed.append(buf.get())

    t0 = time.perf_counter()
    tp = threading.Thread(target=producer)
    tc = threading.Thread(target=consumer)
    tp.start()
    tc.start()
    tp.join()
    tc.join()
    monitor_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    assert len(consumed) == items and consumed[-1] == items - 1

    barrier = ReusableBarrier(workers)
    phase_log = [0] * workers

    def phase_worker(tid: int) -> None:
        for _ in range(phases):
            phase_log[tid] += 1
            barrier.wait()

    t1 = time.perf_counter()
    ts = [threading.Thread(target=phase_worker, args=(i,)) for i in range(workers)]
    for th in ts:
        th.start()
    for th in ts:
        th.join()
    barrier_ms = round((time.perf_counter() - t1) * 1000.0, 2)
    assert all(p == phases for p in phase_log)

    return {"monitor_1500_items_ms": monitor_ms, "barrier_60_phases_ms": barrier_ms}


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    mixes = [("95% Read", 0.95), ("70% Read", 0.70), ("30% Read", 0.30)]
    rw_res = {lbl: bench_rwlock_vs_mutex(r, ops_per_thread=800, n_threads=4) for lbl, r in mixes}
    prim_res = bench_monitor_and_barrier(items=1500, phases=60, workers=4)

    grouped_bar_chart(
        title="Mutex vs. Writer-Preferring RWLock Latency Across Read/Write Mixes",
        subtitle="4 threads x 800 ops: RWLock overhead vs. coarse mutex under Python GIL contention",
        categories=[lbl for lbl, _ in mixes],
        series=[
            ("Coarse Mutex (ms)", [rw_res[lbl]["mutex"] for lbl, _ in mixes]),
            ("Writer-Pref RWLock (ms)", [rw_res[lbl]["rwlock"] for lbl, _ in mixes]),
        ],
        y_label="Elapsed Time (ms)",
        out_path=out_dir / "rwlock_vs_mutex_mixes.svg",
    )

    bar_chart(
        title="Synchronization Primitive Microbenchmarks",
        subtitle="Mesa Monitor (1,500 items) and Sense-Reversing Reusable Barrier (4 threads x 60 phases)",
        labels=["Monitor Buffer (1.5K items)", "Reusable Barrier (60 phases)"],
        values=[prim_res["monitor_1500_items_ms"], prim_res["barrier_60_phases_ms"]],
        y_label="Elapsed Time (ms)",
        out_path=out_dir / "monitor_barrier_latency.svg",
        colors=["#38bdf8", "#34d399"],
    )

    return {"rwlock_vs_mutex_ms": rw_res, "primitives_ms": prim_res}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
