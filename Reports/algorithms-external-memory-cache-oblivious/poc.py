#!/usr/bin/env python3
"""Master's Year 2: Algorithms — External-Memory & Cache-Oblivious Layouts.

Implements two foundational Cache-Oblivious algorithms (Frigo, Leiserson, Prokop,
Ramachandran) that achieve optimal I/O complexity without knowing cache block size B
or cache capacity M:
1. Static Search Tree van Emde Boas (vEB) Recursive Layout vs. BFS Heap Layout:
   Recursively splits tree height h into top subtree of height floor(h/2) and
   bottom subtrees of height ceil(h/2), packing them contiguously in memory.
   Achieves O(log_B N) block transfers for ANY unknown block size B.
2. Cache-Oblivious Divide-and-Conquer Matrix Transpose vs. Naive Row-Major
   Transpose, achieving O(N^2 / B) block transfers under an LRU external cache.
"""

from __future__ import annotations

import json
import math
import random
import sys
from collections import OrderedDict
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


class BlockCacheSim:
    """Ideal-cache / external-memory block simulator with block size B and capacity M."""

    def __init__(self, block_size: int, num_blocks_in_cache: int) -> None:
        self.block_size = block_size
        self.cap = num_blocks_in_cache
        self._cache: OrderedDict[int, None] = OrderedDict()
        self.misses = 0

    def access(self, addr: int) -> None:
        blk = addr // self.block_size
        if blk in self._cache:
            self._cache.move_to_end(blk)
        else:
            self.misses += 1
            self._cache[blk] = None
            if len(self._cache) > self.cap:
                self._cache.popitem(last=False)


# ---------------------------------------------------------------------------
# 1. van Emde Boas (vEB) vs. BFS Static Binary Search Tree Layout
# ---------------------------------------------------------------------------

def build_bfs_tree(sorted_keys: List[int]) -> List[int]:
    """Place sorted keys into 0-indexed complete binary tree (BFS / Eytzinger order)."""
    n = len(sorted_keys)
    tree = [0] * n
    it = iter(sorted_keys)

    def inorder(idx: int) -> None:
        if idx >= n:
            return
        inorder(2 * idx + 1)
        tree[idx] = next(it)
        inorder(2 * idx + 2)

    inorder(0)
    return tree


def compute_veb_permutation(height: int) -> List[int]:
    """Return mapping from vEB memory slot -> BFS node index for a full binary tree of height h."""
    if height == 1:
        return [0]

    def _layout(root_bfs: int, h: int, out: List[int]) -> None:
        if h == 1:
            out.append(root_bfs)
            return
        top_h = h // 2
        bot_h = h - top_h
        # 1. Recursively lay out top subtree of height top_h
        _layout(root_bfs, top_h, out)
        # 2. Collect roots of the 2^top_h bottom subtrees
        level_nodes = [root_bfs]
        for _ in range(top_h):
            nxt: List[int] = []
            for u in level_nodes:
                nxt.append(2 * u + 1)
                nxt.append(2 * u + 2)
            level_nodes = nxt
        for sub_root in level_nodes:
            _layout(sub_root, bot_h, out)

    perm: List[int] = []
    _layout(0, height, perm)
    return perm


def benchmark_tree_layouts(height: int = 13, block_sizes: List[int] = [4, 8, 16, 32], seed: int = 42) -> Dict[str, Dict[str, float]]:
    n = (1 << height) - 1  # 8,191 keys
    keys = [i * 2 for i in range(n)]
    bfs_tree = build_bfs_tree(keys)
    veb_order = compute_veb_permutation(height)
    bfs_to_veb = {bfs_idx: veb_slot for veb_slot, bfs_idx in enumerate(veb_order)}
    veb_tree = [bfs_tree[bfs_idx] for bfs_idx in veb_order]

    rng = random.Random(seed)
    queries = [keys[rng.randrange(n)] for _ in range(400)]

    results: Dict[str, Dict[str, float]] = {}
    for b_size in block_sizes:
        bfs_misses = 0
        veb_misses = 0
        for q in queries:
            # Cold-cache single-query block transfers (models external-memory I/Os per lookup)
            c_bfs = BlockCacheSim(block_size=b_size, num_blocks_in_cache=4)
            idx = 0
            while idx < n:
                c_bfs.access(idx)
                val = bfs_tree[idx]
                if val == q:
                    break
                idx = 2 * idx + 1 if q < val else 2 * idx + 2
            bfs_misses += c_bfs.misses

            c_veb = BlockCacheSim(block_size=b_size, num_blocks_in_cache=4)
            idx = 0
            while idx < n:
                slot = bfs_to_veb[idx]
                c_veb.access(slot)
                val = veb_tree[slot]
                if val == q:
                    break
                idx = 2 * idx + 1 if q < val else 2 * idx + 2
            veb_misses += c_veb.misses

        avg_b = round(bfs_misses / len(queries), 2)
        avg_v = round(veb_misses / len(queries), 2)
        results[f"B={b_size}"] = {
            "bfs_avg_block_transfers": avg_b,
            "veb_avg_block_transfers": avg_v,
            "io_reduction_x": round(avg_b / max(avg_v, 0.01), 2),
        }
    return results


# ---------------------------------------------------------------------------
# 2. Cache-Oblivious Recursive Matrix Transpose vs. Naive Transpose
# ---------------------------------------------------------------------------

def transpose_naive(n: int, cache: BlockCacheSim) -> int:
    base_b = n * n
    for i in range(n):
        for j in range(n):
            cache.access(i * n + j)
            cache.access(base_b + j * n + i)
    return cache.misses


def transpose_cache_oblivious(n: int, cache: BlockCacheSim) -> int:
    base_b = n * n

    def _rec(r0: int, r1: int, c0: int, c1: int) -> None:
        dr, dc = r1 - r0, c1 - c0
        if dr <= 4 and dc <= 4:
            for i in range(r0, r1):
                for j in range(c0, c1):
                    cache.access(i * n + j)
                    cache.access(base_b + j * n + i)
            return
        if dr >= dc:
            rm = (r0 + r1) // 2
            _rec(r0, rm, c0, c1)
            _rec(rm, r1, c0, c1)
        else:
            cm = (c0 + c1) // 2
            _rec(r0, r1, c0, cm)
            _rec(r0, r1, cm, c1)

    _rec(0, n, 0, n)
    return cache.misses


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    tree_res = benchmark_tree_layouts(height=13, block_sizes=[4, 8, 16, 32], seed=42)

    ns = [16, 32, 48, 64]
    naive_m: List[float] = []
    co_m: List[float] = []
    trans_table: Dict[str, Dict[str, float]] = {}
    for n in ns:
        c1 = BlockCacheSim(block_size=8, num_blocks_in_cache=16)
        c2 = BlockCacheSim(block_size=8, num_blocks_in_cache=16)
        m1 = transpose_naive(n, c1)
        m2 = transpose_cache_oblivious(n, c2)
        naive_m.append(float(m1))
        co_m.append(float(m2))
        trans_table[f"N={n}"] = {
            "naive_misses": float(m1),
            "cache_oblivious_misses": float(m2),
            "reduction_x": round(m1 / max(m2, 1), 2),
        }

    grouped_bar_chart(
        title="Search Tree Block Transfers per Lookup: BFS vs. Cache-Oblivious vEB Layout",
        subtitle="8,191-key binary search tree across unknown block sizes B=4..32: vEB achieves O(log_B N)",
        categories=list(tree_res.keys()),
        series=[
            ("BFS Heap Layout (I/Os)", [v["bfs_avg_block_transfers"] for v in tree_res.values()]),
            ("vEB Cache-Oblivious (I/Os)", [v["veb_avg_block_transfers"] for v in tree_res.values()]),
        ],
        y_label="Avg Block Transfers / Lookup",
        out_path=out_dir / "veb_vs_bfs_cache_misses.svg",
    )

    line_chart(
        title="Matrix Transpose Cache Misses: Naive Row-Major vs. Cache-Oblivious Recursive",
        subtitle="External-memory block size B=8, cache capacity M=16 blocks across N=16..64",
        x_labels=[f"N={n}" for n in ns],
        series=[
            ("Naive Row-Major Transpose", naive_m),
            ("Cache-Oblivious Recursive", co_m),
        ],
        y_label="Cache Block Misses",
        out_path=out_dir / "cache_oblivious_transpose.svg",
    )

    return {"tree_layouts": tree_res, "matrix_transpose": trans_table}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
