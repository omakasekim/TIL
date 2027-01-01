#!/usr/bin/env python3
"""EPaxos (Egalitarian Paxos) Leaderless Consensus & Dependency Graph Execution.

Implements:
1. 5-Replica Geo-Distributed WAN Cluster (us-west, us-east, eu-west, ap-east,
   sa-east) with a fixed inter-region RTT matrix.
2. EPaxos Commit Protocol:
   - Any replica acts as command leader for local clients (no WAN forwarding to
     a single leader!).
   - Fast Path (1-RTT to fast quorum F + floor((F+1)/2) = 3): succeeds when all
     fast-quorum replicas report identical interfering dependency sets `deps`.
   - Slow Path (2-RTT via Paxos-Accept to majority quorum F + 1 = 3): triggered
     only when concurrent conflicting commands produce differing `deps`.
3. Deterministic Execution via Tarjan's Strongly Connected Components (SCC):
   - Builds the committed dependency graph across commands, computes SCCs in
     reverse topological order, and breaks cycles deterministically by
     `(seq, replica_id, instance_id)` so every replica executes the EXACT same
     linearizable command order!
4. Benchmarks: compares EPaxos vs. Single-Leader Multi-Paxos WAN commit latency
   across conflict rates {0%, 5%, 15%, 30%, 50%}.
"""

from __future__ import annotations

import json
import random
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterator, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart

REGIONS = ["us-west", "us-east", "eu-west", "ap-east", "sa-east"]
# Symmetric WAN RTT matrix (ms) for 5 geo-distributed regions
RTT_MS: List[List[float]] = [
    [0.0, 68.0, 142.0, 118.0, 175.0],
    [68.0, 0.0, 82.0, 185.0, 115.0],
    [142.0, 82.0, 0.0, 225.0, 190.0],
    [118.0, 185.0, 225.0, 0.0, 290.0],
    [175.0, 115.0, 190.0, 290.0, 0.0],
]


@dataclass
class CommandInstance:
    cmd_id: Tuple[int, int]  # (replica_id, instance_idx)
    key: str
    seq: int
    deps: Set[Tuple[int, int]] = field(default_factory=set)
    fast_path: bool = True
    commit_latency_ms: float = 0.0


def tarjan_scc(nodes: List[Tuple[int, int]], adj: Dict[Tuple[int, int], Set[Tuple[int, int]]]) -> List[List[Tuple[int, int]]]:
    """Tarjan's algorithm returning SCCs in topological execution order (dependencies first)."""
    index_counter = 0
    stack: List[Tuple[int, int]] = []
    on_stack: Set[Tuple[int, int]] = set()
    indices: Dict[Tuple[int, int], int] = {}
    lowlink: Dict[Tuple[int, int], int] = {}
    sccs: List[List[Tuple[int, int]]] = []

    # Explicit call stack: a hot key links thousands of commands into one chain, too deep to recurse
    calls: List[Tuple[Tuple[int, int], Iterator[Tuple[int, int]]]] = []

    def enter(v: Tuple[int, int]) -> None:
        nonlocal index_counter
        indices[v] = index_counter
        lowlink[v] = index_counter
        index_counter += 1
        stack.append(v)
        on_stack.add(v)
        calls.append((v, iter(sorted(adj.get(v, set())))))

    for node in sorted(nodes):
        if node in indices:
            continue
        enter(node)
        while calls:
            v, successors = calls[-1]
            for w in successors:
                if w not in indices:
                    enter(w)
                    break
                if w in on_stack:
                    lowlink[v] = min(lowlink[v], indices[w])
            else:
                calls.pop()
                if calls:
                    parent = calls[-1][0]
                    lowlink[parent] = min(lowlink[parent], lowlink[v])
                if lowlink[v] == indices[v]:
                    comp: List[Tuple[int, int]] = []
                    while True:
                        w = stack.pop()
                        on_stack.remove(w)
                        comp.append(w)
                        if w == v:
                            break
                    sccs.append(comp)
    return sccs


def execute_dependency_graph(instances: Dict[Tuple[int, int], CommandInstance]) -> List[Tuple[int, int]]:
    """EPaxos deterministic execution order: Tarjan SCCs -> sort within each SCC by (seq, cmd_id)."""
    adj = {cid: set(inst.deps) for cid, inst in instances.items()}
    sccs = tarjan_scc(list(instances.keys()), adj)
    exec_order: List[Tuple[int, int]] = []
    for comp in sccs:
        comp_sorted = sorted(comp, key=lambda cid: (instances[cid].seq, cid))
        exec_order.extend(comp_sorted)
    return exec_order


def _quorum_rtt(src: int, quorum_size: int) -> float:
    """RTT from src to the closest `quorum_size - 1` remote replicas (src itself is 1 vote)."""
    others = sorted(RTT_MS[src][dst] for dst in range(len(REGIONS)) if dst != src)
    return others[quorum_size - 2]


def simulate_workload(conflict_prob: float, n_cmds: int = 200, seed: int = 42) -> Dict[str, object]:
    """Simulate n_cmds across all 5 regions under EPaxos vs. Single-Leader Multi-Paxos (leader=us-east)."""
    rng = random.Random(seed)
    n_rep = len(REGIONS)
    fast_q = 3  # Fast quorum F + floor((F+1)/2) = 3 for N=5, F=2: 2 remotes + self
    classic_q = 3  # Classic majority quorum = 3 (2 remotes + self)
    leader = 1  # us-east single leader for Multi-Paxos

    instances: Dict[Tuple[int, int], CommandInstance] = {}
    per_replica_seq = [0] * n_rep
    key_last_cmd: Dict[str, Tuple[int, int]] = {}

    epaxos_lats: List[float] = []
    multipaxos_lats: List[float] = []
    fast_count = 0

    for step in range(n_cmds):
        r = rng.randrange(n_rep)
        per_replica_seq[r] += 1
        cid = (r, per_replica_seq[r])

        # Determine if this command conflicts with a hot shared key or uses an independent key
        is_conflict = rng.random() < conflict_prob
        key = "hot_key" if is_conflict else f"key_{step}"
        deps: Set[Tuple[int, int]] = set()
        if key in key_last_cmd:
            deps.add(key_last_cmd[key])

        # Concurrent conflict probability triggers EPaxos slow path (2 RTTs)
        # Fast path succeeds when no concurrent conflicting command is in-flight at fast quorum
        prev = key_last_cmd.get(key)
        concurrent_race = is_conflict and (step > 0) and (rng.random() < 0.75) and prev is not None
        if concurrent_race and prev is not None:
            # Create a mutual dependency cycle with the previous conflicting command to test Tarjan SCC!
            instances[prev].deps.add(cid)
            lat_ep = _quorum_rtt(r, fast_q) + _quorum_rtt(r, classic_q)
            fast_ok = False
        else:
            lat_ep = _quorum_rtt(r, fast_q)
            fast_ok = True
            fast_count += 1

        seq = 1 + max((instances[d].seq for d in deps), default=0)
        instances[cid] = CommandInstance(cmd_id=cid, key=key, seq=seq, deps=deps, fast_path=fast_ok, commit_latency_ms=lat_ep)
        key_last_cmd[key] = cid
        epaxos_lats.append(lat_ep)

        # Single-leader Multi-Paxos: forward to leader (1 RTT if r != leader) + leader 1 RTT to majority
        fwd_rtt = RTT_MS[r][leader] if r != leader else 0.0
        mp_lat = fwd_rtt + _quorum_rtt(leader, classic_q)
        multipaxos_lats.append(mp_lat)

    # Verify deterministic execution: shuffling insertion order yields IDENTICAL execution sequence!
    order_a = execute_dependency_graph(instances)
    shuffled_keys = list(instances.keys())
    rng.shuffle(shuffled_keys)
    shuffled_map = {k: instances[k] for k in shuffled_keys}
    order_b = execute_dependency_graph(shuffled_map)
    assert order_a == order_b and len(order_a) == n_cmds

    return {
        "conflict_pct": int(conflict_prob * 100),
        "epaxos_avg_ms": round(sum(epaxos_lats) / len(epaxos_lats), 1),
        "multipaxos_avg_ms": round(sum(multipaxos_lats) / len(multipaxos_lats), 1),
        "fast_path_pct": round(100.0 * fast_count / n_cmds, 1),
        "deterministic_order_verified": order_a == order_b,
    }


def run_benchmarks() -> Dict[str, object]:
    rows = [simulate_workload(p, n_cmds=200, seed=42 + int(p * 100)) for p in (0.0, 0.05, 0.15, 0.30, 0.50)]
    return {"conflict_rows": rows}


def main() -> None:
    res = run_benchmarks()
    out_dir = Path(__file__).parent / "charts"

    line_chart(
        title="Geo-Distributed WAN Commit Latency: EPaxos vs. Multi-Paxos",
        subtitle="5-region WAN cluster: leaderless 1-RTT fast path wins under low-to-moderate conflict",
        x_labels=[f"{r['conflict_pct']}% conf" for r in res["conflict_rows"]],
        series=[
            ("EPaxos Avg (ms)", [r["epaxos_avg_ms"] for r in res["conflict_rows"]]),
            ("Multi-Paxos Avg (ms)", [r["multipaxos_avg_ms"] for r in res["conflict_rows"]]),
        ],
        y_label="Avg Commit Latency (ms)",
        out_path=out_dir / "epaxos_vs_multipaxos_latency.svg",
    )

    grouped_bar_chart(
        title="EPaxos Fast-Path (1-RTT) Commit Rate Across Conflict Levels",
        subtitle="Percentage of commands committing in 1 WAN RTT without Paxos-Accept slow path",
        categories=[f"{r['conflict_pct']}%" for r in res["conflict_rows"]],
        series=[("1-RTT Fast Path (%)", [r["fast_path_pct"] for r in res["conflict_rows"]])],
        y_label="Fast-Path Rate (%)",
        out_path=out_dir / "epaxos_fast_path_rate.svg",
    )

    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
