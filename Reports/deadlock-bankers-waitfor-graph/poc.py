#!/usr/bin/env python3
"""Deadlock Avoidance & Detection: Banker's Algorithm vs. Wait-For Graph Cycle Recovery.

Implements:
1. Dijkstra's Banker's Algorithm (safety sequence finder + tentative request admission).
2. Resource-Allocation Wait-For Graph (WFG) with DFS cycle detection and recovery by
   preempting the lowest-numbered process of each cycle.
Benchmarks Banker's conservative denial vs. WFG optimistic admission across contention levels.
"""

from __future__ import annotations

import json
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


@dataclass
class BankersState:
    available: List[int]
    maximum: List[List[int]]
    allocation: List[List[int]]

    def need(self) -> List[List[int]]:
        return [
            [self.maximum[i][j] - self.allocation[i][j] for j in range(len(self.available))]
            for i in range(len(self.maximum))
        ]

    def find_safe_sequence(self) -> Optional[List[int]]:
        n = len(self.maximum)
        m = len(self.available)
        work = list(self.available)
        finish = [False] * n
        need = self.need()
        seq: List[int] = []

        while len(seq) < n:
            progressed = False
            for i in range(n):
                if not finish[i] and all(need[i][j] <= work[j] for j in range(m)):
                    for j in range(m):
                        work[j] += self.allocation[i][j]
                    finish[i] = True
                    seq.append(i)
                    progressed = True
            if not progressed:
                return None
        return seq

    def try_request(self, pid: int, req: List[int]) -> bool:
        need = self.need()
        m = len(self.available)
        if any(req[j] > need[pid][j] or req[j] > self.available[j] for j in range(m)):
            return False
        for j in range(m):
            self.available[j] -= req[j]
            self.allocation[pid][j] += req[j]
        if self.find_safe_sequence() is not None:
            return True
        # Roll back unsafe allocation
        for j in range(m):
            self.available[j] += req[j]
            self.allocation[pid][j] -= req[j]
        return False


class WaitForGraph:
    """Directed Wait-For Graph with DFS cycle detection and victim removal."""

    def __init__(self) -> None:
        self.edges: Dict[int, Set[int]] = {}

    def add_wait(self, waiter: int, holder: int) -> None:
        if waiter != holder:
            self.edges.setdefault(waiter, set()).add(holder)

    def remove_process(self, pid: int) -> None:
        self.edges.pop(pid, None)
        for deps in self.edges.values():
            deps.discard(pid)

    def find_cycle(self) -> Optional[List[int]]:
        color: Dict[int, int] = {}  # 0=white, 1=gray, 2=black
        parent: Dict[int, int] = {}
        nodes = set(self.edges.keys()) | {v for vs in self.edges.values() for v in vs}

        for start in sorted(nodes):
            if color.get(start, 0) != 0:
                continue
            stack: List[Tuple[int, List[int]]] = [(start, sorted(self.edges.get(start, set())))]
            color[start] = 1
            while stack:
                u, nbrs = stack[-1]
                if nbrs:
                    v = nbrs.pop()
                    st = color.get(v, 0)
                    if st == 0:
                        parent[v] = u
                        color[v] = 1
                        stack.append((v, sorted(self.edges.get(v, set()))))
                    elif st == 1:
                        # Reconstruct cycle v -> ... -> u -> v
                        cycle = [v]
                        cur = u
                        while cur != v:
                            cycle.append(cur)
                            cur = parent[cur]
                        cycle.reverse()
                        return cycle
                else:
                    color[u] = 2
                    stack.pop()
        return None


def simulate_contention(num_locks: int, num_procs: int = 8, trials: int = 80, seed: int = 42) -> Dict[str, float]:
    """Compare Banker's admission vs. optimistic locking + WFG cycle detection & rollback."""
    rng = random.Random(seed)
    banker_granted = 0
    banker_denied = 0
    wfg_deadlocks = 0
    wfg_rollbacks = 0

    for _ in range(trials):
        # Banker's trial: 3 resource types with capacity proportional to num_locks
        cap = [num_locks, num_locks, num_locks]
        max_claim = [[rng.randint(1, max(1, num_locks - 1)) for _ in range(3)] for _ in range(num_procs)]
        alloc = [[0, 0, 0] for _ in range(num_procs)]
        state = BankersState(available=list(cap), maximum=max_claim, allocation=alloc)
        for _step in range(num_procs * 2):
            p = rng.randrange(num_procs)
            need = state.need()[p]
            req = [rng.randint(0, min(1, need[j])) for j in range(3)]
            if any(req):
                if state.try_request(p, req):
                    banker_granted += 1
                else:
                    banker_denied += 1

        # WFG trial: each process holds 1 lock and requests 1 other lock
        locks_held = [rng.randrange(num_locks) for _ in range(num_procs)]
        holder_by_lock: Dict[int, int] = {}
        for p, lk in enumerate(locks_held):
            holder_by_lock.setdefault(lk, p)
        wfg = WaitForGraph()
        for p in range(num_procs):
            target = rng.randrange(num_locks)
            if target in holder_by_lock and holder_by_lock[target] != p:
                wfg.add_wait(p, holder_by_lock[target])
        cycle = wfg.find_cycle()
        if cycle is not None:
            wfg_deadlocks += 1
            while cycle is not None:
                victim = min(cycle)
                wfg.remove_process(victim)
                wfg_rollbacks += 1
                cycle = wfg.find_cycle()

    total_reqs = max(banker_granted + banker_denied, 1)
    return {
        "banker_grant_rate_pct": round(banker_granted / total_reqs * 100.0, 2),
        "banker_denial_rate_pct": round(banker_denied / total_reqs * 100.0, 2),
        "wfg_deadlock_rate_pct": round(wfg_deadlocks / trials * 100.0, 2),
        "wfg_avg_rollbacks": round(wfg_rollbacks / trials, 3),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    lock_counts = [3, 5, 8, 12]
    sweep = {lc: simulate_contention(num_locks=lc, num_procs=8, trials=80, seed=42 + lc) for lc in lock_counts}

    line_chart(
        title="Contention Sweep: Banker's Denial Rate vs. Optimistic WFG Deadlock Rate",
        subtitle="Fewer shared locks intensify contention; Banker's denies unsafe requests proactively",
        x_labels=[f"{lc} locks" for lc in lock_counts],
        series=[
            ("Banker's Denial Rate (%)", [sweep[lc]["banker_denial_rate_pct"] for lc in lock_counts]),
            ("WFG Deadlock Rate (%)", [sweep[lc]["wfg_deadlock_rate_pct"] for lc in lock_counts]),
        ],
        y_label="Rate (%)",
        out_path=out_dir / "deadlock_contention_sweep.svg",
    )

    grouped_bar_chart(
        title="Banker's Admission Rate Across Lock Pool Sizes (8 Concurrent Processes)",
        subtitle="More capacity raises safe-state admission; deadlocks become rarer from 8 locks on",
        categories=[f"{lc} locks" for lc in lock_counts],
        series=[
            ("Banker's Grant Rate (%)", [sweep[lc]["banker_grant_rate_pct"] for lc in lock_counts]),
            ("WFG Deadlock Rate (%)", [sweep[lc]["wfg_deadlock_rate_pct"] for lc in lock_counts]),
        ],
        y_label="Percent (%)",
        out_path=out_dir / "bankers_vs_wfg_rates.svg",
    )

    return {"contention_sweep": {str(k): v for k, v in sweep.items()}}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
