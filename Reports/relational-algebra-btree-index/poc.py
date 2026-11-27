#!/usr/bin/env python3
"""Database Internals: B+Tree Index & Relational Algebra Join Strategies.

Implements:
1. Order-M B+Tree with internal-node splits, leaf-level sibling links, exact point lookup,
   and O(log N + K) range scans.
2. Relational Algebra execution engine: Selection, Projection, Nested-Loop Join (O(N*M)),
   Grace-style In-Memory Hash Join (O(N+M)), and B+Tree Index-Nested-Loop Join.
Benchmarks point/range query speedups and join latencies across table cardinalities.
"""

from __future__ import annotations

import bisect
import json
import random
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart


@dataclass
class BPlusNode:
    is_leaf: bool
    keys: List[int] = field(default_factory=list)
    children: List[Any] = field(default_factory=list)  # BPlusNode for internal, row dicts for leaf
    next_leaf: Optional[BPlusNode] = None


class BPlusTree:
    """In-memory B+Tree index supporting insert, point lookup, and leaf-linked range scans."""

    def __init__(self, order: int = 16) -> None:
        assert order >= 4
        self.order = order
        self.root = BPlusNode(is_leaf=True)
        self.height = 1

    def _find_leaf(self, key: int) -> Tuple[BPlusNode, List[Tuple[BPlusNode, int]]]:
        node = self.root
        path: List[Tuple[BPlusNode, int]] = []
        while not node.is_leaf:
            idx = bisect.bisect_right(node.keys, key)
            path.append((node, idx))
            node = node.children[idx]
        return node, path

    def insert(self, key: int, value: Any) -> None:
        leaf, path = self._find_leaf(key)
        idx = bisect.bisect_left(leaf.keys, key)
        if idx < len(leaf.keys) and leaf.keys[idx] == key:
            leaf.children[idx].append(value)
            return
        leaf.keys.insert(idx, key)
        leaf.children.insert(idx, [value])

        if len(leaf.keys) < self.order:
            return

        # Split leaf
        mid = len(leaf.keys) // 2
        right = BPlusNode(is_leaf=True, keys=leaf.keys[mid:], children=leaf.children[mid:], next_leaf=leaf.next_leaf)
        leaf.keys = leaf.keys[:mid]
        leaf.children = leaf.children[:mid]
        leaf.next_leaf = right
        promote_key = right.keys[0]
        left_child: BPlusNode = leaf
        right_child: BPlusNode = right

        while path:
            parent, c_idx = path.pop()
            parent.keys.insert(c_idx, promote_key)
            parent.children.insert(c_idx + 1, right_child)
            if len(parent.keys) < self.order:
                return
            p_mid = len(parent.keys) // 2
            up_key = parent.keys[p_mid]
            new_right = BPlusNode(
                is_leaf=False,
                keys=parent.keys[p_mid + 1 :],
                children=parent.children[p_mid + 1 :],
            )
            parent.keys = parent.keys[:p_mid]
            parent.children = parent.children[: p_mid + 1]
            promote_key = up_key
            left_child = parent
            right_child = new_right

        self.root = BPlusNode(is_leaf=False, keys=[promote_key], children=[left_child, right_child])
        self.height += 1

    def search(self, key: int) -> List[Any]:
        leaf, _ = self._find_leaf(key)
        idx = bisect.bisect_left(leaf.keys, key)
        if idx < len(leaf.keys) and leaf.keys[idx] == key:
            return list(leaf.children[idx])
        return []

    def range_scan(self, lo: int, hi: int) -> List[Any]:
        leaf, _ = self._find_leaf(lo)
        out: List[Any] = []
        while leaf is not None:
            for k, vals in zip(leaf.keys, leaf.children):
                if k > hi:
                    return out
                if k >= lo:
                    out.extend(vals)
            leaf = leaf.next_leaf
        return out


# ---------------------------------------------------------------------------
# Relational Algebra Operators
# ---------------------------------------------------------------------------

def select(rows: List[Dict[str, Any]], pred) -> List[Dict[str, Any]]:
    return [r for r in rows if pred(r)]


def project(rows: List[Dict[str, Any]], cols: Tuple[str, ...]) -> List[Dict[str, Any]]:
    return [{c: r[c] for c in cols} for r in rows]


def nested_loop_join(left: List[Dict[str, Any]], right: List[Dict[str, Any]], lk: str, rk: str) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    return [(l, r) for l in left for r in right if l[lk] == r[rk]]


def hash_join(left: List[Dict[str, Any]], right: List[Dict[str, Any]], lk: str, rk: str) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    ht: Dict[Any, List[Dict[str, Any]]] = {}
    for r in right:
        ht.setdefault(r[rk], []).append(r)
    out: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    for l in left:
        for r in ht.get(l[lk], ()):
            out.append((l, r))
    return out


def btree_index_join(left: List[Dict[str, Any]], right_idx: BPlusTree, lk: str) -> List[Tuple[Dict[str, Any], Dict[str, Any]]]:
    out: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    for l in left:
        for r in right_idx.search(l[lk]):
            out.append((l, r))
    return out


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(42)

    # 1. Range scan: Full Table Scan vs. B+Tree Range Scan
    n_rows = 4000
    rows = [{"id": i, "dept": i % 40, "salary": 50000 + (i * 17) % 100000} for i in range(n_rows)]
    rng.shuffle(rows)
    tree = BPlusTree(order=16)
    for r in rows:
        tree.insert(r["id"], r)

    t0 = time.perf_counter()
    for lo in range(0, 3000, 150):
        res_scan = select(rows, lambda r, lo=lo: lo <= r["id"] <= lo + 80)
    full_scan_ms = round((time.perf_counter() - t0) * 1000.0, 3)

    t1 = time.perf_counter()
    for lo in range(0, 3000, 150):
        res_idx = tree.range_scan(lo, lo + 80)
    btree_scan_ms = round((time.perf_counter() - t1) * 1000.0, 3)
    assert len(res_scan) == len(res_idx)

    # 2. Join Scaling: Nested-Loop vs. Hash Join vs. B+Tree Index Join
    sizes = [150, 300, 500, 800]
    nlj_ms, hj_ms, idxj_ms = [], [], []
    for sz in sizes:
        orders = [{"oid": i, "cid": i % sz} for i in range(sz)]
        customers = [{"cid": i, "tier": i % 3} for i in range(sz)]
        rng.shuffle(customers)
        c_idx = BPlusTree(order=16)
        for c in customers:
            c_idx.insert(c["cid"], c)

        t_a = time.perf_counter()
        j1 = nested_loop_join(orders, customers, "cid", "cid")
        nlj_ms.append(round((time.perf_counter() - t_a) * 1000.0, 3))

        t_b = time.perf_counter()
        j2 = hash_join(orders, customers, "cid", "cid")
        hj_ms.append(round((time.perf_counter() - t_b) * 1000.0, 3))

        t_c = time.perf_counter()
        j3 = btree_index_join(orders, c_idx, "cid")
        idxj_ms.append(round((time.perf_counter() - t_c) * 1000.0, 3))
        assert len(j1) == len(j2) == len(j3) == sz

    line_chart(
        title="Relational Join Scaling: Nested-Loop O(N^2) vs. Hash & B+Tree Index Join",
        subtitle="Hash Join O(N+M) and B+Tree Index Join O(N log M) avoid quadratic blowup",
        x_labels=[f"N={s}" for s in sizes],
        series=[
            ("Nested-Loop Join (ms)", nlj_ms),
            ("B+Tree Index Join (ms)", idxj_ms),
            ("Hash Join (ms)", hj_ms),
        ],
        y_label="Join Time (ms)",
        out_path=out_dir / "join_algorithm_scaling.svg",
    )

    bar_chart(
        title="Range Query Latency (20 Queries over 4,000 Rows, Width = 80 Keys)",
        subtitle=f"B+Tree (height={tree.height}, order=16) leaf-linked scan vs. full table scan",
        labels=["Full Table Scan", "B+Tree Range Scan"],
        values=[full_scan_ms, btree_scan_ms],
        y_label="Total Time (ms, lower is better)",
        out_path=out_dir / "btree_vs_full_scan.svg",
        colors=["#f43f5e", "#34d399"],
    )

    return {
        "btree_height": tree.height,
        "range_scan_ms": {"full_table_scan": full_scan_ms, "btree_range_scan": btree_scan_ms},
        "join_ms": {"sizes": sizes, "nested_loop": nlj_ms, "hash_join": hj_ms, "btree_index_join": idxj_ms},
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
