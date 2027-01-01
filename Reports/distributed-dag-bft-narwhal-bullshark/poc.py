#!/usr/bin/env python3
"""PhD Year 2: DAG-Based BFT Consensus (Narwhal Mempool + Bullshark Ordering).

Implements the decoupled Narwhal + Bullshark DAG-BFT architecture for n = 3f + 1:
- Narwhal Certified DAG: in each round r, honest validators create a DAG vertex
  carrying a transaction batch and >= 2f+1 parent certificates from round r-1
- Bullshark Zero-Overhead Ordering:
  - Even rounds r = 2, 4, 6, ... designate a deterministic leader anchor vertex A_r
  - Commit rule: A_r commits directly if >= f+1 vertices in round r+1 causally link A_r
  - Recursive causal history commit: when A_r commits, Bullshark walks backward
    through previously uncommitted anchors reachable from A_r and deterministically
    orders the entire causal cone (guaranteeing identical total order at all honest nodes!)
- Tests both fault-free and f-Byzantine-omission executions
"""

from __future__ import annotations

import json
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart

VertexId = Tuple[int, int]  # (round, author_id)


@dataclass(frozen=True)
class DAGVertex:
    vid: VertexId
    round_num: int
    author: int
    parents: Tuple[VertexId, ...]  # >= 2f+1 strong edges to round r-1 (empty for round 0)
    tx_count: int


class BullsharkNode:
    """Single validator maintaining a local view of the Narwhal DAG and Bullshark ledger."""

    def __init__(self, node_id: int, n: int) -> None:
        self.node_id = node_id
        self.n = n
        self.f = (n - 1) // 3
        self.quorum = 2 * self.f + 1
        self.dag: Dict[VertexId, DAGVertex] = {}
        self.committed_vertices: Set[VertexId] = set()
        self.ordered_ledger: List[VertexId] = []
        self.committed_anchors: List[VertexId] = []

    def add_vertex(self, v: DAGVertex) -> bool:
        """Accept a certified DAG vertex if it has a quorum of distinct, known parents one round earlier."""
        if v.round_num > 0:
            if len(set(v.parents)) < self.quorum:
                return False
            if any(p[0] != v.round_num - 1 for p in v.parents):
                return False
            if not all(p in self.dag for p in v.parents):
                return False
        self.dag[v.vid] = v
        return True

    def anchor_author(self, even_round: int) -> int:
        return (even_round // 2) % self.n

    def causal_cone(self, root: VertexId) -> List[VertexId]:
        """Collect all uncommitted vertices causally reachable from `root` in deterministic order."""
        visited: Set[VertexId] = set()
        stack = [root]
        while stack:
            cur = stack.pop()
            if cur in visited or cur in self.committed_vertices:
                continue
            visited.add(cur)
            for p in self.dag[cur].parents:
                if p not in visited and p not in self.committed_vertices:
                    stack.append(p)
        # Canonical deterministic topological order: sort by (round, author)
        return sorted(visited)

    def has_path(self, src: VertexId, dst: VertexId) -> bool:
        """Check if there is a directed causal path from src down to dst in the DAG."""
        if src == dst:
            return True
        if src[0] <= dst[0]:
            return False
        visited: Set[VertexId] = {src}
        stack = [src]
        while stack:
            cur = stack.pop()
            for p in self.dag[cur].parents:
                if p == dst:
                    return True
                if p[0] > dst[0] and p not in visited:
                    visited.add(p)
                    stack.append(p)
        return False

    def try_commit(self, current_round: int) -> List[VertexId]:
        """Run Bullshark commit rule on even round r = current_round - 1."""
        if current_round < 3 or current_round % 2 == 0:
            return []
        anchor_round = current_round - 1
        anchor_id = (anchor_round, self.anchor_author(anchor_round))
        if anchor_id not in self.dag or anchor_id in self.committed_vertices:
            return []

        # Count votes: vertices in `current_round` with direct parent edge to `anchor_id`
        votes = sum(
            1
            for vid, v in self.dag.items()
            if vid[0] == current_round and anchor_id in v.parents
        )
        if votes < self.f + 1:
            return []

        # Anchor commits! Walk back to find any earlier skipped anchors reachable from anchor_id
        anchors_to_commit: List[VertexId] = [anchor_id]
        cur_anchor = anchor_id
        r = anchor_round - 2
        while r >= 2:
            prev_anchor = (r, self.anchor_author(r))
            if prev_anchor in self.committed_vertices:
                break
            if prev_anchor in self.dag and self.has_path(cur_anchor, prev_anchor):
                anchors_to_commit.append(prev_anchor)
                cur_anchor = prev_anchor
            r -= 2

        anchors_to_commit.reverse()
        newly_ordered: List[VertexId] = []
        for anc in anchors_to_commit:
            cone = self.causal_cone(anc)
            for vid in cone:
                self.committed_vertices.add(vid)
                self.ordered_ledger.append(vid)
                newly_ordered.append(vid)
            self.committed_anchors.append(anc)
        return newly_ordered


def simulate_narwhal_bullshark(
    n: int,
    rounds: int = 20,
    batch_txs: int = 500,
    byzantine_silent: int = 0,
    seed: int = 2026,
) -> Dict[str, object]:
    """Simulate n = 3f+1 validators building a Narwhal DAG and committing via Bullshark."""
    rng = random.Random(seed + n * 17 + byzantine_silent * 101)
    f = (n - 1) // 3
    assert byzantine_silent <= f, "BFT safety requires byzantine_silent <= f"
    honest_ids = list(range(n - byzantine_silent))
    nodes = [BullsharkNode(i, n) for i in honest_ids]

    t0 = time.perf_counter()
    # Round 0 genesis vertices from all honest nodes
    round_vertices: Dict[int, List[DAGVertex]] = {0: []}
    for i in honest_ids:
        v0 = DAGVertex(vid=(0, i), round_num=0, author=i, parents=(), tx_count=batch_txs)
        round_vertices[0].append(v0)
        for nd in nodes:
            nd.add_vertex(v0)

    commit_delays: List[int] = []
    for r in range(1, rounds + 1):
        prev_vids = [v.vid for v in round_vertices[r - 1]]
        round_vertices[r] = []
        for i in honest_ids:
            # Each honest node references a deterministic quorum of >= 2f+1 parents from r-1
            # (simulating slight asynchronous delivery variance while keeping >= 2f+1)
            k_parents = min(len(prev_vids), max(2 * f + 1, len(prev_vids) - (1 if len(prev_vids) > 2 * f + 1 and rng.random() < 0.25 else 0)))
            chosen = tuple(sorted(rng.sample(prev_vids, k_parents)))
            vr = DAGVertex(vid=(r, i), round_num=r, author=i, parents=chosen, tx_count=batch_txs)
            round_vertices[r].append(vr)

        # Deliver round r vertices to all honest nodes (different delivery orders!)
        for nd in nodes:
            shuffled = list(round_vertices[r])
            rng.shuffle(shuffled)
            for vr in shuffled:
                assert nd.add_vertex(vr)
            committed = nd.try_commit(r)
            if committed and nd.node_id == 0:
                for vid in committed:
                    commit_delays.append(r - vid[0])

    ms = (time.perf_counter() - t0) * 1000.0

    # Safety verification: EVERY honest validator has the EXACT SAME total order of committed vertices!
    ref_ledger = nodes[0].ordered_ledger
    for nd in nodes[1:]:
        assert nd.ordered_ledger == ref_ledger, "BFT Safety Violation: divergent ledgers!"

    total_txs = sum(nodes[0].dag[vid].tx_count for vid in ref_ledger)
    avg_delay = sum(commit_delays) / max(len(commit_delays), 1)
    return {
        "n": n,
        "f": f,
        "byzantine_silent": byzantine_silent,
        "rounds": rounds,
        "dag_vertices": len(nodes[0].dag),
        "committed_vertices": len(ref_ledger),
        "committed_anchors": len(nodes[0].committed_anchors),
        "total_committed_txs": total_txs,
        "txs_per_round": round(total_txs / rounds, 1),
        "avg_commit_latency_rounds": round(avg_delay, 2),
        "sim_ms": round(ms, 2),
        "safety_verified": True,
    }


def run_benchmarks() -> Dict[str, object]:
    ns = [4, 7, 10, 13]
    clean_rows: List[Dict[str, object]] = []
    faulty_rows: List[Dict[str, object]] = []

    for n in ns:
        f = (n - 1) // 3
        clean_rows.append(simulate_narwhal_bullshark(n=n, rounds=20, byzantine_silent=0))
        faulty_rows.append(simulate_narwhal_bullshark(n=n, rounds=20, byzantine_silent=f))

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="Narwhal + Bullshark Throughput (Committed Tx / Round)",
        subtitle="20 rounds: linear in n without faults; silent anchors at the end leave rounds uncommitted",
        categories=[f"n={r['n']} (f={r['f']})" for r in clean_rows],
        series=[
            ("Fault-Free (0 faulty)", [float(r["txs_per_round"]) for r in clean_rows]),
            ("Max Byzantine (f silent)", [float(r["txs_per_round"]) for r in faulty_rows]),
        ],
        y_label="Committed Tx / Round",
        out_path=charts_dir / "bullshark_throughput_scaling.svg",
    )

    line_chart(
        title="Bullshark Average Vertex Commit Latency (DAG Rounds)",
        subtitle="Even-round anchor commits incur ~2-4 rounds latency; silent anchors cause skip-recovery",
        x_labels=[f"n={r['n']}" for r in clean_rows],
        series=[
            ("Fault-Free Latency", [float(r["avg_commit_latency_rounds"]) for r in clean_rows]),
            ("f-Byzantine Latency", [float(r["avg_commit_latency_rounds"]) for r in faulty_rows]),
        ],
        y_label="Avg Commit Latency (Rounds)",
        out_path=charts_dir / "bullshark_commit_latency.svg",
    )

    return {"fault_free": clean_rows, "byzantine_f": faulty_rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
