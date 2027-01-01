#!/usr/bin/env python3
"""Master's Year 2: Databases — Learned Indexes (2-Stage RMI) vs. B+Tree.

Implements:
1. Two-Stage Recursive Model Index (RMI, Kraska et al.):
   - Stage 1 root linear model routes key k to one of M Stage 2 leaf models.
   - Each Stage 2 leaf model fits a linear CDF approximation pos = a*k + b and
     records its exact maximum prediction error `max_err`.
   - Lookup evaluates 2 affine ops + bounded binary search within [pred-err, pred+err].
2. B+Tree Index (order 32) on the exact same sorted key array.
3. Compares index memory footprint (bytes) and average key comparisons per lookup
   across Uniform, Lognormal, and Clustered key distributions (10,000 keys).
"""

from __future__ import annotations

import json
import math
import random
import sys
from bisect import bisect_left
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart


def fit_linear_ols(xs: List[int], ys: List[int]) -> Tuple[float, float]:
    """Ordinary least squares linear fit y = slope * x + intercept."""
    n = len(xs)
    if n <= 1:
        return 0.0, float(ys[0] if ys else 0)
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = sum((x - mx) ** 2 for x in xs)
    slope = num / den if den > 1e-12 else 0.0
    intercept = my - slope * mx
    return slope, intercept


@dataclass
class LinearModel:
    slope: float
    intercept: float
    max_err: int = 0

    def predict(self, key: int) -> float:
        return self.slope * key + self.intercept


class TwoStageRMI:
    """2-stage Recursive Model Index with exact error bounds."""

    def __init__(self, keys: List[int], num_leaf_models: int = 64) -> None:
        self.keys = keys
        self.n = len(keys)
        self.num_leaves = num_leaf_models
        # Stage 1: linear map from key -> leaf model index [0, num_leaves - 1]
        k_min, k_max = keys[0], keys[-1]
        span = max(k_max - k_min, 1)
        self.root = LinearModel(
            slope=(num_leaf_models - 1) / span,
            intercept=-k_min * (num_leaf_models - 1) / span,
        )
        buckets_x: List[List[int]] = [[] for _ in range(num_leaf_models)]
        buckets_y: List[List[int]] = [[] for _ in range(num_leaf_models)]
        for pos, k in enumerate(keys):
            m_idx = max(0, min(num_leaf_models - 1, int(self.root.predict(k))))
            buckets_x[m_idx].append(k)
            buckets_y[m_idx].append(pos)

        self.leaves: List[LinearModel] = []
        for m_idx in range(num_leaf_models):
            xs, ys = buckets_x[m_idx], buckets_y[m_idx]
            if not xs:
                self.leaves.append(LinearModel(0.0, 0.0, 0))
                continue
            slope, intercept = fit_linear_ols(xs, ys)
            err = 0
            for k, pos in zip(xs, ys):
                pred = max(0, min(self.n - 1, int(round(slope * k + intercept))))
                err = max(err, abs(pred - pos))
            self.leaves.append(LinearModel(slope, intercept, err))

    def memory_bytes(self) -> int:
        # Each model stores 2 float64 (slope, intercept) + 1 int32 (max_err) = 20 bytes
        return (1 + self.num_leaves) * 20

    def lookup(self, key: int) -> Tuple[int, int]:
        """Return (index_or_-1, comparisons_performed)."""
        m_idx = max(0, min(self.num_leaves - 1, int(self.root.predict(key))))
        leaf = self.leaves[m_idx]
        pred = max(0, min(self.n - 1, int(round(leaf.predict(key)))))
        lo = max(0, pred - leaf.max_err)
        hi = min(self.n - 1, pred + leaf.max_err)
        comps = 0
        while lo <= hi:
            mid = (lo + hi) // 2
            comps += 1
            val = self.keys[mid]
            if val == key:
                return mid, comps
            if val < key:
                lo = mid + 1
            else:
                hi = mid - 1
        return -1, comps


class BPlusTreeIndex:
    """Compact B+Tree built over a sorted key array (page fanout = 32)."""

    def __init__(self, keys: List[int], fanout: int = 32) -> None:
        self.keys = keys
        self.fanout = fanout
        self.levels: List[List[List[int]]] = []
        # Leaf pages hold slices of keys; internal nodes hold separator keys
        leaves = [keys[i : i + fanout] for i in range(0, len(keys), fanout)]
        self.levels.append(leaves)
        cur = [page[0] for page in leaves]
        while len(cur) > 1:
            nodes = [cur[i : i + fanout] for i in range(0, len(cur), fanout)]
            self.levels.append(nodes)
            cur = [node[0] for node in nodes]
        self.levels.reverse()  # root at index 0

    def memory_bytes(self) -> int:
        # Internal levels store 8-byte keys + 8-byte child pointers (exclude base key array)
        internal_entries = sum(len(node) for lvl in self.levels[:-1] for node in lvl)
        return internal_entries * 16

    def lookup(self, key: int) -> Tuple[int, int]:
        comps = 0
        node_idx = 0
        for lvl_idx in range(len(self.levels) - 1):
            node = self.levels[lvl_idx][node_idx]
            # Binary search separator keys within internal node
            lo, hi = 0, len(node) - 1
            child_off = 0
            while lo <= hi:
                mid = (lo + hi) // 2
                comps += 1
                if node[mid] <= key:
                    child_off = mid
                    lo = mid + 1
                else:
                    hi = mid - 1
            node_idx = node_idx * self.fanout + child_off

        leaf = self.levels[-1][node_idx]
        lo, hi = 0, len(leaf) - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            comps += 1
            if leaf[mid] == key:
                return node_idx * self.fanout + mid, comps
            if leaf[mid] < key:
                lo = mid + 1
            else:
                hi = mid - 1
        return -1, comps


def generate_datasets(n: int = 8192, seed: int = 42) -> Dict[str, List[int]]:
    rng = random.Random(seed)
    uniform = sorted(set(rng.sample(range(1, n * 100), n)))
    # Thin the distinct values at random: taking the n smallest would cut off the long upper tail
    distinct = sorted(set(int(math.exp(rng.gauss(10.0, 0.8))) for _ in range(n * 2)))
    lognormal = sorted(random.Random(seed + 1).sample(distinct, min(n, len(distinct))))
    clustered: List[int] = []
    for c in range(16):
        base = c * 1_000_000
        for _ in range(n // 16):
            clustered.append(base + rng.randrange(0, 50_000))
    clustered = sorted(set(clustered))
    return {"Uniform": uniform, "Lognormal": lognormal, "Clustered": clustered}


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    datasets = generate_datasets(n=8192, seed=42)
    rng = random.Random(99)
    summary: Dict[str, Dict[str, float]] = {}
    cats = list(datasets.keys())
    rmi_mem_kb: List[float] = []
    bt_mem_kb: List[float] = []
    rmi_comps: List[float] = []
    bt_comps: List[float] = []

    for name, keys in datasets.items():
        rmi = TwoStageRMI(keys, num_leaf_models=64)
        bt = BPlusTreeIndex(keys, fanout=32)
        queries = [keys[rng.randrange(len(keys))] for _ in range(500)]
        tot_r, tot_b = 0, 0
        for q in queries:
            idx_r, cr = rmi.lookup(q)
            idx_b, cb = bt.lookup(q)
            assert idx_r == idx_b and keys[idx_r] == q
            tot_r += cr
            tot_b += cb

        rm_kb = round(rmi.memory_bytes() / 1024.0, 2)
        bm_kb = round(bt.memory_bytes() / 1024.0, 2)
        avg_r = round(tot_r / len(queries), 2)
        avg_b = round(tot_b / len(queries), 2)
        rmi_mem_kb.append(rm_kb)
        bt_mem_kb.append(bm_kb)
        rmi_comps.append(avg_r)
        bt_comps.append(avg_b)
        summary[name] = {
            "num_keys": float(len(keys)),
            "rmi_bytes": float(rmi.memory_bytes()),
            "btree_bytes": float(bt.memory_bytes()),
            "rmi_avg_comparisons": avg_r,
            "btree_avg_comparisons": avg_b,
            "memory_reduction_x": round(bt.memory_bytes() / rmi.memory_bytes(), 2),
        }

    grouped_bar_chart(
        title="Index Metadata Memory Footprint: 2-Stage RMI vs. B+Tree (8,192 Keys)",
        subtitle="RMI stores 65 linear models (1.27 KiB) vs. B+Tree internal separator pages (~4.1 KiB)",
        categories=cats,
        series=[("B+Tree Index (KiB)", bt_mem_kb), ("2-Stage RMI (KiB)", rmi_mem_kb)],
        y_label="Index Size (KiB)",
        out_path=out_dir / "rmi_vs_btree_memory.svg",
    )

    grouped_bar_chart(
        title="Average Key Comparisons per Point Lookup: RMI vs. B+Tree",
        subtitle="500 exact lookups per distribution: RMI shines on smooth CDFs; long tails and cluster gaps widen error bounds",
        categories=cats,
        series=[("B+Tree (Fanout=32)", bt_comps), ("2-Stage RMI (64 Leaves)", rmi_comps)],
        y_label="Avg Key Comparisons",
        out_path=out_dir / "rmi_vs_btree_comparisons.svg",
    )

    return {"distributions": summary}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
