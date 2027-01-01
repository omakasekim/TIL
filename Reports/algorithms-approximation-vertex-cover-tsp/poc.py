#!/usr/bin/env python3
"""Masters-Y1 Module 19: Approximation Algorithms — Vertex Cover & Metric TSP.

Implements and benchmarks provable approximation algorithms against exact OPT:
1. Minimum Vertex Cover:
   - Exact Branch-and-Bound solver (exponential worst case)
   - 2-Approximation Maximal Matching algorithm (provably <= 2 * OPT)
   - High-Degree Greedy heuristic (tight in practice, O(log n) worst case)
2. Metric Traveling Salesperson Problem (2D Euclidean TSP):
   - Exact Held-Karp Dynamic Programming O(n^2 2^n)
   - 2-Approximation MST Double-Tree DFS Preorder Tour
   - 1.5-Approximation Christofides-Style (MST + Min-Weight Odd-Vertex Matching + Eulerian Shortcut)
"""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart

Edge = Tuple[int, int]


# ---------------------------------------------------------------------------
# 1. Vertex Cover: Exact vs. 2-Approx Matching vs. Greedy
# ---------------------------------------------------------------------------

def exact_vertex_cover(edges: List[Edge]) -> Set[int]:
    """Branch-and-bound exact minimum vertex cover."""
    best: List[Set[int]] = [set(v for e in edges for v in e)]

    def recurse(rem: List[Edge], chosen: Set[int]) -> None:
        if len(chosen) >= len(best[0]):
            return
        if not rem:
            best[0] = set(chosen)
            return
        u, v = rem[0]
        # Branch 1: pick u
        chosen.add(u)
        recurse([e for e in rem if u not in e], chosen)
        chosen.remove(u)
        # Branch 2: pick v
        chosen.add(v)
        recurse([e for e in rem if v not in e], chosen)
        chosen.remove(v)

    recurse(edges, set())
    return best[0]


def approx_2_vertex_cover(edges: List[Edge]) -> Set[int]:
    """Maximal matching 2-approximation: pick both endpoints of each uncovered edge."""
    cover: Set[int] = set()
    for u, v in edges:
        if u not in cover and v not in cover:
            cover.add(u)
            cover.add(v)
    return cover


def greedy_vertex_cover(edges: List[Edge]) -> Set[int]:
    rem = list(edges)
    cover: Set[int] = set()
    while rem:
        deg: Dict[int, int] = {}
        for u, v in rem:
            deg[u] = deg.get(u, 0) + 1
            deg[v] = deg.get(v, 0) + 1
        top = max(deg, key=lambda k: (deg[k], -k))
        cover.add(top)
        rem = [e for e in rem if top not in e]
    return cover


def is_valid_vc(edges: List[Edge], cover: Set[int]) -> bool:
    return all((u in cover or v in cover) for u, v in edges)


# ---------------------------------------------------------------------------
# 2. Metric TSP: Held-Karp Exact vs. 2-Approx MST vs. 1.5-Approx Christofides
# ---------------------------------------------------------------------------

def dist_matrix(pts: List[Tuple[float, float]]) -> List[List[float]]:
    n = len(pts)
    return [[math.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1]) for j in range(n)] for i in range(n)]


def tour_length(tour: List[int], d: List[List[float]]) -> float:
    return sum(d[tour[i]][tour[(i + 1) % len(tour)]] for i in range(len(tour)))


def held_karp_exact_tsp(d: List[List[float]]) -> float:
    n = len(d)
    # dp[(mask, last)] = min cost from 0 visiting `mask` ending at `last`
    dp: Dict[Tuple[int, int], float] = {(1 << i, i): d[0][i] for i in range(1, n)}
    for sz in range(2, n):
        nxt_dp: Dict[Tuple[int, int], float] = {}
        for (mask, last), cost in dp.items():
            for nxt in range(1, n):
                if mask & (1 << nxt):
                    continue
                nm = mask | (1 << nxt)
                nc = cost + d[last][nxt]
                if nc < nxt_dp.get((nm, nxt), float("inf")):
                    nxt_dp[(nm, nxt)] = nc
        dp = nxt_dp
    full = ((1 << n) - 1) ^ 1
    return min(dp[(full, last)] + d[last][0] for last in range(1, n))


def prim_mst(d: List[List[float]]) -> List[Edge]:
    n = len(d)
    in_tree = [False] * n
    in_tree[0] = True
    edges: List[Edge] = []
    for _ in range(n - 1):
        best_w = float("inf")
        best_e = (0, 0)
        for u in range(n):
            if not in_tree[u]:
                continue
            for v in range(n):
                if not in_tree[v] and d[u][v] < best_w:
                    best_w = d[u][v]
                    best_e = (u, v)
        in_tree[best_e[1]] = True
        edges.append(best_e)
    return edges


def tsp_mst_2approx(d: List[List[float]]) -> float:
    n = len(d)
    adj: List[List[int]] = [[] for _ in range(n)]
    for u, v in prim_mst(d):
        adj[u].append(v)
        adj[v].append(u)
    visited = [False] * n
    order: List[int] = []

    def dfs(u: int) -> None:
        visited[u] = True
        order.append(u)
        for w in adj[u]:
            if not visited[w]:
                dfs(w)

    dfs(0)
    return tour_length(order, d)


def min_weight_perfect_matching(odd: List[int], d: List[List[float]]) -> List[Edge]:
    """Exact DP minimum-weight perfect matching for <= 14 odd-degree vertices."""
    m = len(odd)
    memo: Dict[int, Tuple[float, List[Edge]]] = {0: (0.0, [])}

    def solve(mask: int) -> Tuple[float, List[Edge]]:
        if mask in memo:
            return memo[mask]
        # Pick lowest set bit i
        i = (mask & -mask).bit_length() - 1
        best_cost = float("inf")
        best_pairs: List[Edge] = []
        rest = mask ^ (1 << i)
        for j in range(i + 1, m):
            if rest & (1 << j):
                sub_c, sub_p = solve(rest ^ (1 << j))
                c = d[odd[i]][odd[j]] + sub_c
                if c < best_cost:
                    best_cost = c
                    best_pairs = [(odd[i], odd[j])] + sub_p
        memo[mask] = (best_cost, best_pairs)
        return memo[mask]

    _, pairs = solve((1 << m) - 1)
    return pairs


def tsp_christofides_1_5approx(d: List[List[float]]) -> float:
    n = len(d)
    mst = prim_mst(d)
    deg = [0] * n
    multigraph: Dict[int, List[int]] = {i: [] for i in range(n)}
    for u, v in mst:
        deg[u] += 1
        deg[v] += 1
        multigraph[u].append(v)
        multigraph[v].append(u)

    odd = [i for i in range(n) if deg[i] % 2 == 1]
    for u, v in min_weight_perfect_matching(odd, d):
        multigraph[u].append(v)
        multigraph[v].append(u)

    # Hierholzer's Eulerian circuit
    stack = [0]
    circuit: List[int] = []
    while stack:
        v = stack[-1]
        if multigraph[v]:
            nxt = multigraph[v].pop()
            multigraph[nxt].remove(v)
            stack.append(nxt)
        else:
            circuit.append(stack.pop())

    # Shortcut repeated vertices to obtain Hamiltonian cycle
    seen: Set[int] = set()
    tour: List[int] = []
    for v in circuit:
        if v not in seen:
            seen.add(v)
            tour.append(v)
    return tour_length(tour, d)


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Vertex Cover across 4 random Erdos-Renyi graph sizes
    vc_sizes = [12, 16, 20, 24]
    vc_2apx_ratios, vc_grd_ratios = [], []
    vc_table: Dict[str, Dict[str, float]] = {}
    for n in vc_sizes:
        rng = random.Random(100 + n)
        edges = [(i, j) for i in range(n) for j in range(i + 1, n) if rng.random() < 0.25]
        opt = len(exact_vertex_cover(edges))
        c2 = len(approx_2_vertex_cover(edges))
        cg = len(greedy_vertex_cover(edges))
        r2 = round(c2 / max(1, opt), 3)
        rg = round(cg / max(1, opt), 3)
        vc_2apx_ratios.append(r2)
        vc_grd_ratios.append(rg)
        vc_table[f"n_{n}"] = {"opt": float(opt), "2approx_ratio": r2, "greedy_ratio": rg}

    grouped_bar_chart(
        title="Vertex Cover Empirical Approximation Ratio (ALG / OPT)",
        subtitle="Maximal Matching is guaranteed <= 2.0x OPT; Greedy stays near 1.0-1.15x on random graphs",
        categories=[f"n={n}" for n in vc_sizes],
        series=[
            ("2-Approx Matching", vc_2apx_ratios),
            ("High-Degree Greedy", vc_grd_ratios),
        ],
        y_label="Approximation Ratio (ALG / OPT)",
        out_path=out_dir / "approx_vertex_cover_ratio.svg",
    )

    # 2. Metric TSP across 4 Euclidean instance sizes (n=8..14 for exact Held-Karp)
    tsp_sizes = [8, 10, 12, 14]
    mst_ratios, chr_ratios = [], []
    tsp_table: Dict[str, Dict[str, float]] = {}
    for n in tsp_sizes:
        rng = random.Random(200 + n)
        pts = [(rng.uniform(0, 100), rng.uniform(0, 100)) for _ in range(n)]
        d = dist_matrix(pts)
        opt = held_karp_exact_tsp(d)
        c_mst = tsp_mst_2approx(d)
        c_chr = tsp_christofides_1_5approx(d)
        rm = round(c_mst / opt, 3)
        rc = round(c_chr / opt, 3)
        mst_ratios.append(rm)
        chr_ratios.append(rc)
        tsp_table[f"n_{n}"] = {"opt_len": round(opt, 2), "mst_2approx_ratio": rm, "christofides_ratio": rc}

    chr_wins = sum(c < m for c, m in zip(chr_ratios, mst_ratios))
    grouped_bar_chart(
        title="Metric TSP Empirical Approximation Ratio vs. Exact Held-Karp OPT",
        subtitle=f"Christofides (<= 1.5x bound) beats MST Double-Tree (<= 2.0x bound) on {chr_wins} of {len(tsp_sizes)} instances",
        categories=[f"n={n} Cities" for n in tsp_sizes],
        series=[
            ("MST 2-Approx", mst_ratios),
            ("Christofides 1.5-Approx", chr_ratios),
        ],
        y_label="Tour Length Ratio (ALG / OPT)",
        out_path=out_dir / "approx_tsp_ratio.svg",
    )

    return {"vertex_cover": vc_table, "metric_tsp": tsp_table}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
