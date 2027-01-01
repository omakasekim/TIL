#!/usr/bin/env python3
"""Geo-Replicated Operation-Based CRDTs (OR-Set) over Causal Stable Broadcast.

Implements from scratch using only Python's standard library:
1. 5-region geo-distributed network simulator (US-East, US-West, EU-Central,
   AP-East, AP-South) with realistic inter-region WAN RTT matrix, jittered
   out-of-order message delivery, and temporary network partitions.
2. Tagged Causal Stable Broadcast (TCSB):
   - Vector-clock delivery guard ensures an operation from `src` is delivered
     only when `msg.vc[src] == local_vc[src] + 1` and `msg.vc[k] <= local_vc[k]`
     for all `k != src` (zero causal anomalies).
   - Tracks peer vector-clock stability matrix to compute the causally stable
     frontier `min_r VC[r][k]` for safe garbage collection of OR-Set tombstones.
3. Operation-Based Observed-Remove Set (OR-Set) with add-wins semantics:
   - Verifies Strong Eventual Consistency (SEC): all 5 regions converge to
     identical set contents despite concurrent add/remove conflicts, out-of-order
     WAN delivery, and partition healing.
   - Models local CRDT write latency vs. Strong Leader (US-East) WAN quorum
     latency from the delay matrix, and counts the tombstones that causal-stability
     GC reclaims in the simulation.
"""

from __future__ import annotations

import heapq
import json
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart

REGIONS = ["US-East", "US-West", "EU-Central", "AP-East", "AP-South"]

# Symmetric inter-region one-way latency matrix (ms)
ONE_WAY_MS: List[List[float]] = [
    [0.5, 34.0, 42.0, 108.0, 118.0],   # US-East
    [34.0, 0.5, 72.0, 62.0, 98.0],     # US-West
    [42.0, 72.0, 0.5, 112.0, 82.0],    # EU-Central
    [108.0, 62.0, 112.0, 0.5, 44.0],   # AP-East
    [118.0, 98.0, 82.0, 44.0, 0.5],    # AP-South
]


@dataclass(frozen=True)
class CausalOp:
    origin: int
    seq: int
    vc: Tuple[int, ...]
    kind: str  # "ADD" or "REMOVE"
    element: str
    tag: Tuple[int, int]  # (origin, seq) for ADD; unused for REMOVE
    observed_tags: Tuple[Tuple[int, int], ...]  # tags observed at remove time


class CausalORSetReplica:
    """Operation-based OR-Set replica over Tagged Causal Stable Broadcast."""

    def __init__(self, replica_id: int, num_replicas: int, enable_gc: bool = True) -> None:
        self.rid = replica_id
        self.n = num_replicas
        self.enable_gc = enable_gc
        self.vc: List[int] = [0] * num_replicas
        # Knowledge matrix: known_vc[peer][k] = latest seq from k known to be delivered at peer
        self.known_vc: List[List[int]] = [[0] * num_replicas for _ in range(num_replicas)]
        self.holdback: List[CausalOp] = []
        # OR-Set state: element -> set of live (origin, seq) tags
        self.live_tags: Dict[str, Set[Tuple[int, int]]] = {}
        # Tombstones retained until causally stable: (tag, removal_vc)
        self.tombstones: Dict[Tuple[int, int], Tuple[int, ...]] = {}
        self.delivered_count = 0
        self.buffered_out_of_order = 0
        self.gc_reclaimed = 0

    def local_add(self, element: str) -> CausalOp:
        self.vc[self.rid] += 1
        self.known_vc[self.rid] = list(self.vc)
        tag = (self.rid, self.vc[self.rid])
        op = CausalOp(
            origin=self.rid,
            seq=self.vc[self.rid],
            vc=tuple(self.vc),
            kind="ADD",
            element=element,
            tag=tag,
            observed_tags=(),
        )
        self._apply_effect(op)
        return op

    def local_remove(self, element: str) -> CausalOp:
        self.vc[self.rid] += 1
        self.known_vc[self.rid] = list(self.vc)
        obs = tuple(sorted(self.live_tags.get(element, set())))
        op = CausalOp(
            origin=self.rid,
            seq=self.vc[self.rid],
            vc=tuple(self.vc),
            kind="REMOVE",
            element=element,
            tag=(self.rid, self.vc[self.rid]),
            observed_tags=obs,
        )
        self._apply_effect(op)
        return op

    def _can_deliver(self, op: CausalOp) -> bool:
        if op.vc[op.origin] != self.vc[op.origin] + 1:
            return False
        for k in range(self.n):
            if k != op.origin and op.vc[k] > self.vc[k]:
                return False
        return True

    def receive(self, op: CausalOp) -> int:
        """Receive remote CausalOp; buffer in holdback if causal deps unsatisfied."""
        if op.origin == self.rid:
            return 0
        if not self._can_deliver(op):
            self.buffered_out_of_order += 1
            self.holdback.append(op)
            return 0

        delivered = 0
        self._deliver_single(op)
        delivered += 1

        # Drain holdback queue while any buffered op becomes causally ready
        progressed = True
        while progressed:
            progressed = False
            remaining: List[CausalOp] = []
            for pending in self.holdback:
                if self._can_deliver(pending):
                    self._deliver_single(pending)
                    delivered += 1
                    progressed = True
                else:
                    remaining.append(pending)
            self.holdback = remaining
        return delivered

    def _deliver_single(self, op: CausalOp) -> None:
        self.vc[op.origin] += 1
        self.known_vc[self.rid] = list(self.vc)
        for k in range(self.n):
            if op.vc[k] > self.known_vc[op.origin][k]:
                self.known_vc[op.origin][k] = op.vc[k]
        self._apply_effect(op)
        self.delivered_count += 1
        if self.enable_gc:
            self._gc_stable_tombstones()

    def _apply_effect(self, op: CausalOp) -> None:
        if op.kind == "ADD":
            if op.tag not in self.tombstones:
                self.live_tags.setdefault(op.element, set()).add(op.tag)
        elif op.kind == "REMOVE":
            cur = self.live_tags.get(op.element)
            for t in op.observed_tags:
                if cur is not None:
                    cur.discard(t)
                self.tombstones[t] = op.vc
            if cur is not None and not cur:
                del self.live_tags[op.element]

    def _gc_stable_tombstones(self) -> None:
        """Reclaim tombstones whose removal vector clock is <= min_r known_vc[r]."""
        stable_frontier = [
            min(self.known_vc[r][k] for r in range(self.n)) for k in range(self.n)
        ]
        to_delete = [
            tag
            for tag, rem_vc in self.tombstones.items()
            if all(rem_vc[k] <= stable_frontier[k] for k in range(self.n))
        ]
        for tag in to_delete:
            del self.tombstones[tag]
            self.gc_reclaimed += 1

    def elements(self) -> Set[str]:
        return {e for e, tags in self.live_tags.items() if tags}


def simulate_geo_cluster(
    num_ops: int = 300,
    enable_gc: bool = True,
    seed: int = 2026,
) -> Tuple[List[CausalORSetReplica], List[Tuple[int, int]], Dict[str, object]]:
    """Run a 5-region WAN simulation with jittered delivery & temporary partition."""
    rng = random.Random(seed)
    n = len(REGIONS)
    replicas = [CausalORSetReplica(i, n, enable_gc=enable_gc) for i in range(n)]
    # Event queue: (deliver_time_ms, tie_breaker, dst_rid, CausalOp)
    net_q: List[Tuple[float, int, int, CausalOp]] = []
    tie = 0
    key_pool = [f"item_{k}" for k in range(25)]
    tombstone_trace: List[Tuple[int, int]] = []

    now_ms = 0.0
    for step in range(1, num_ops + 1):
        now_ms += rng.uniform(2.0, 8.0)

        # Deliver all network packets arriving by `now_ms`
        while net_q and net_q[0][0] <= now_ms:
            _, _, dst, op = heapq.heappop(net_q)
            replicas[dst].receive(op)

        src = rng.randrange(n)
        elem = rng.choice(key_pool)
        if elem in replicas[src].elements() and rng.random() < 0.48:
            op = replicas[src].local_remove(elem)
        else:
            op = replicas[src].local_add(elem)

        # Broadcast to all peers with realistic WAN latency + heavy jitter + partition window
        for dst in range(n):
            if dst == src:
                continue
            base = ONE_WAY_MS[src][dst]
            # Simulate temporary partition isolating AP-South (region 4) during steps 80..120
            partition_delay = 350.0 if (80 <= step <= 120 and (src == 4 or dst == 4)) else 0.0
            jitter = rng.uniform(0.0, 25.0)
            deliver_at = now_ms + base + jitter + partition_delay
            tie += 1
            heapq.heappush(net_q, (deliver_at, tie, dst, op))

        if step % 50 == 0:
            avg_tombs = sum(len(r.tombstones) for r in replicas) // n
            tombstone_trace.append((step, avg_tombs))

    # Drain remaining in-flight packets after partition heals
    while net_q:
        _, _, dst, op = heapq.heappop(net_q)
        replicas[dst].receive(op)

    # Verify Strong Eventual Consistency (SEC): all replicas have identical sets & empty holdback
    canonical = replicas[0].elements()
    for r in replicas:
        assert not r.holdback, f"Replica {r.rid} has {len(r.holdback)} undelivered causal ops"
        assert r.elements() == canonical, f"SEC violation on replica {r.rid}"

    stats = {
        "converged_elements": len(canonical),
        "total_out_of_order_buffered": sum(r.buffered_out_of_order for r in replicas),
        "final_avg_tombstones": round(sum(len(r.tombstones) for r in replicas) / n, 1),
        "total_gc_reclaimed": sum(r.gc_reclaimed for r in replicas),
    }
    return replicas, tombstone_trace, stats


def run_benchmarks() -> Dict[str, object]:
    t0 = time.perf_counter()
    _, trace_nogc, stats_nogc = simulate_geo_cluster(num_ops=300, enable_gc=False, seed=2026)
    _, trace_gc, stats_gc = simulate_geo_cluster(num_ops=300, enable_gc=True, seed=2026)

    # Model client write latency (nothing here is timed):
    # - Causal CRDT local write: assumed 0.8 ms local commit
    # - Strong Leader (US-East) quorum write: 2 * one_way(region, US-East) + 2 * quorum_rtt(42 ms)
    strong_latencies: List[float] = []
    crdt_latencies: List[float] = []
    quorum_commit_rtt = 2.0 * sorted(ONE_WAY_MS[0])[2]  # median (3rd of 5) peer RTT from US-East
    for idx in range(len(REGIONS)):
        fwd_rtt = 0.0 if idx == 0 else 2.0 * ONE_WAY_MS[idx][0]
        strong_latencies.append(round(fwd_rtt + quorum_commit_rtt, 1))
        crdt_latencies.append(0.8)

    charts_dir = Path(__file__).parent / "charts"
    bar_chart(
        title="Geo-Replicated Write Latency: Strong Leader (US-East) vs. Causal CRDT",
        subtitle="Strong quorum requires WAN forwarding + majority RTT; Causal CRDT commits locally in 0.8 ms",
        labels=REGIONS,
        values=strong_latencies,
        y_label="Strong Write RTT (ms)",
        out_path=charts_dir / "geo_write_latency_comparison.svg",
    )

    line_chart(
        title="OR-Set Tombstone Metadata Growth: No GC vs. Causal Stability GC",
        subtitle="Tracking min_r VC[r] frontier reclaims causally stable tombstones across 5 regions",
        x_labels=[f"{s} ops" for s, _ in trace_gc],
        series=[
            ("No Tombstone GC", [float(v) for _, v in trace_nogc]),
            ("Causal Stability GC", [float(v) for _, v in trace_gc]),
        ],
        y_label="Avg Tombstones / Replica",
        out_path=charts_dir / "causal_tombstone_gc.svg",
    )

    return {
        "runtime_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "regions": REGIONS,
        "strong_leader_write_ms": dict(zip(REGIONS, strong_latencies)),
        "causal_crdt_write_ms": 0.8,
        "no_gc_stats": stats_nogc,
        "with_gc_stats": stats_gc,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
