#!/usr/bin/env python3
"""Graduate Module 02: Distributed Consensus (Raft), Vector Clocks & Consistent Hashing.

Implements:
1. Raft Consensus Safety & Fault-Injection Simulator:
   - Leader election, majority quorum commit, network partition isolation, and
     stale-leader fencing (verifies Election Safety & State Machine Safety).
2. Vector Clocks for causal ordering & concurrent conflict detection.
3. Consistent Hashing Ring (Virtual Nodes vs. Naive Modulo) measuring key
   remapping fraction when cluster membership scales from N to N+1 nodes.
"""

from __future__ import annotations

import bisect
import hashlib
import json
import random
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


# ---------------------------------------------------------------------------
# 1. Raft Consensus Simulator (Election, Log Replication & Partition Fencing)
# ---------------------------------------------------------------------------

@dataclass
class LogEntry:
    term: int
    cmd: str


@dataclass
class RaftNode:
    node_id: int
    term: int = 0
    role: str = "FOLLOWER"  # FOLLOWER, CANDIDATE, LEADER
    voted_for: int | None = None
    log: List[LogEntry] = field(default_factory=list)
    commit_index: int = 0


class RaftCluster:
    def __init__(self, n: int = 5) -> None:
        self.nodes = [RaftNode(i) for i in range(n)]
        self.partitioned: Set[int] = set()  # isolated nodes

    def _reachable(self, a: int, b: int) -> bool:
        return (a in self.partitioned) == (b in self.partitioned)

    def elect_leader(self, candidate_id: int) -> bool:
        cand = self.nodes[candidate_id]
        cand.term += 1
        cand.role = "CANDIDATE"
        cand.voted_for = candidate_id
        votes = 1
        last_idx = len(cand.log)
        last_term = cand.log[-1].term if cand.log else 0

        for peer in self.nodes:
            if peer.node_id == candidate_id or not self._reachable(candidate_id, peer.node_id):
                continue
            if peer.term > cand.term:
                cand.term = peer.term
                cand.role = "FOLLOWER"
                return False
            peer_last_term = peer.log[-1].term if peer.log else 0
            up_to_date = (last_term, last_idx) >= (peer_last_term, len(peer.log))
            if (peer.term < cand.term or peer.voted_for in (None, candidate_id)) and up_to_date:
                peer.term = cand.term
                peer.role = "FOLLOWER"
                peer.voted_for = candidate_id
                votes += 1

        if votes > len(self.nodes) // 2:
            cand.role = "LEADER"
            return True
        return False

    def append_command(self, leader_id: int, cmd: str) -> bool:
        leader = self.nodes[leader_id]
        if leader.role != "LEADER":
            return False
        entry = LogEntry(leader.term, cmd)
        leader.log.append(entry)
        acks = 1
        for peer in self.nodes:
            if peer.node_id == leader_id or not self._reachable(leader_id, peer.node_id):
                continue
            if peer.term > leader.term:
                leader.term = peer.term
                leader.role = "FOLLOWER"
                return False
            peer.term = leader.term
            peer.role = "FOLLOWER"
            peer.log = list(leader.log)
            acks += 1

        if acks > len(self.nodes) // 2:
            leader.commit_index = len(leader.log)
            for peer in self.nodes:
                if self._reachable(leader_id, peer.node_id):
                    peer.commit_index = leader.commit_index
            return True
        return False

    def verify_safety_invariants(self) -> Tuple[bool, str]:
        # Election safety: at most 1 leader per term
        leaders_by_term: Dict[int, List[int]] = {}
        for n in self.nodes:
            if n.role == "LEADER":
                leaders_by_term.setdefault(n.term, []).append(n.node_id)
        for term, ids in leaders_by_term.items():
            if len(ids) > 1:
                return False, f"Two leaders in term {term}: {ids}"

        # State machine safety: committed entries at same index must match
        for i in range(len(self.nodes)):
            for j in range(i + 1, len(self.nodes)):
                min_c = min(self.nodes[i].commit_index, self.nodes[j].commit_index)
                for idx in range(min_c):
                    if self.nodes[i].log[idx] != self.nodes[j].log[idx]:
                        return False, f"Committed log mismatch at index {idx}"
        return True, "OK"


# ---------------------------------------------------------------------------
# 2. Vector Clocks
# ---------------------------------------------------------------------------

def vc_compare(a: Dict[str, int], b: Dict[str, int]) -> str:
    keys = set(a) | set(b)
    le = all(a.get(k, 0) <= b.get(k, 0) for k in keys)
    ge = all(a.get(k, 0) >= b.get(k, 0) for k in keys)
    if le and ge:
        return "EQUAL"
    if le:
        return "BEFORE"
    if ge:
        return "AFTER"
    return "CONCURRENT"


# ---------------------------------------------------------------------------
# 3. Consistent Hashing Ring (Virtual Nodes vs. Modulo Rebalance)
# ---------------------------------------------------------------------------

def _hash32(key: str) -> int:
    return int.from_bytes(hashlib.blake2b(key.encode(), digest_size=4).digest(), "big")


class ConsistentHashRing:
    def __init__(self, nodes: List[str], vnodes: int = 128) -> None:
        self.vnodes = vnodes
        self.ring: List[Tuple[int, str]] = []
        for n in nodes:
            self.add_node(n)

    def add_node(self, node: str) -> None:
        for v in range(self.vnodes):
            h = _hash32(f"{node}#v{v}")
            bisect.insort(self.ring, (h, node))

    def get_node(self, key: str) -> str:
        h = _hash32(key)
        idx = bisect.bisect_left(self.ring, (h, ""))
        if idx == len(self.ring):
            idx = 0
        return self.ring[idx][1]


def bench_rebalance(num_keys: int = 10_000, n_nodes: int = 8) -> Dict[str, Dict[str, float]]:
    keys = [f"obj:{i}" for i in range(num_keys)]
    nodes_before = [f"node-{i}" for i in range(n_nodes)]
    nodes_after = nodes_before + [f"node-{n_nodes}"]

    def load_std_pct(counts: List[int]) -> float:
        mean = num_keys / len(counts)
        var = sum((c - mean) ** 2 for c in counts) / len(counts)
        return round((var ** 0.5) / mean * 100.0, 2)

    # Naive modulo
    mod_before = {k: _hash32(k) % n_nodes for k in keys}
    mod_moved = sum(1 for k in keys if (_hash32(k) % (n_nodes + 1)) != mod_before[k])

    mod_counts = [0] * (n_nodes + 1)
    for k in keys:
        mod_counts[_hash32(k) % (n_nodes + 1)] += 1
    results: Dict[str, Dict[str, float]] = {
        "naive_modulo": {
            "moved_pct": round(mod_moved / num_keys * 100.0, 2),
            "std_dev_pct": load_std_pct(mod_counts),
        }
    }
    for vnodes in (1, 16, 128):
        ring1 = ConsistentHashRing(nodes_before, vnodes=vnodes)
        m1 = {k: ring1.get_node(k) for k in keys}
        ring2 = ConsistentHashRing(nodes_after, vnodes=vnodes)
        m2 = {k: ring2.get_node(k) for k in keys}
        moved = sum(1 for k in keys if m1[k] != m2[k])
        counts: Dict[str, int] = {n: 0 for n in nodes_after}
        for n in m2.values():
            counts[n] += 1
        results[f"ring_v{vnodes}"] = {
            "moved_pct": round(moved / num_keys * 100.0, 2),
            "std_dev_pct": load_std_pct(list(counts.values())),
        }
    return results


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Raft partition safety scenario
    cluster = RaftCluster(5)
    assert cluster.elect_leader(0)
    assert cluster.append_command(0, "SET x=1")
    # Partition old leader (0, 1) from majority (2, 3, 4)
    cluster.partitioned = {0, 1}
    stale_ok = cluster.append_command(0, "SET x=999_STALE")  # must fail (no quorum)
    new_elec = cluster.elect_leader(2)
    new_ok = cluster.append_command(2, "SET x=2")
    # Heal partition
    cluster.partitioned = set()
    heal_ok = cluster.append_command(2, "SET x=3")
    safe, msg = cluster.verify_safety_invariants()

    rebal = bench_rebalance(num_keys=10_000, n_nodes=8)

    bar_chart(
        title="Key Migration Fraction on Cluster Scale-Out (8 -> 9 Nodes)",
        subtitle="Consistent Hashing moves 12-14% (ideal 1/9 = 11.1%) vs. Naive Modulo moving ~89% of keys",
        labels=["Naive Modulo", "Ring (1 vnode)", "Ring (16 vnodes)", "Ring (128 vnodes)"],
        values=[
            rebal["naive_modulo"]["moved_pct"],
            rebal["ring_v1"]["moved_pct"],
            rebal["ring_v16"]["moved_pct"],
            rebal["ring_v128"]["moved_pct"],
        ],
        y_label="Keys Remapped (%)",
        out_path=out_dir / "consistent_hashing_rebalance.svg",
        colors=["#f43f5e", "#f59e0b", "#38bdf8", "#34d399"],
    )

    bar_chart(
        title="Consistent Hashing Load Imbalance (Coefficient of Variation)",
        subtitle="Increasing virtual nodes from 1 to 128 shrinks per-node load skew dramatically",
        labels=["1 vnode", "16 vnodes", "128 vnodes"],
        values=[
            rebal["ring_v1"]["std_dev_pct"],
            rebal["ring_v16"]["std_dev_pct"],
            rebal["ring_v128"]["std_dev_pct"],
        ],
        y_label="Load Std Dev (% of Mean)",
        out_path=out_dir / "consistent_hashing_skew.svg",
        colors=["#f43f5e", "#f59e0b", "#34d399"],
    )

    return {
        "raft_partition_test": {
            "stale_leader_blocked": not stale_ok,
            "majority_elected_new_leader": new_elec,
            "majority_commit_ok": new_ok,
            "post_heal_commit_ok": heal_ok,
            "safety_invariants_ok": safe,
            "detail": msg,
        },
        "rebalance_benchmark": rebal,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
