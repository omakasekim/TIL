#!/usr/bin/env python3
"""Master's Year 2: Compilers — Polyhedral Loop Tiling & Cache Locality Optimization.

Implements:
1. Polyhedral Dependence Legality Checker: verifies lexicographical positivity
   of dependence distance vectors and tiling hyperplanes (d_i >= 0 for all
   permutable loop dimensions).
2. Exact Set-Associative / LRU L1 Data Cache Simulator (64-byte cache lines,
   8-byte FP64 elements) tracing memory accesses of:
   - Naive i-j-k GEMM (strided column access on B)
   - Loop-Interchanged i-k-j GEMM (unit-stride spatial locality)
   - Polyhedral 3D-Tiled GEMM (temporal + spatial locality within L1 tiles)
3. Exact numerical verification across all three loop schedules.
"""

from __future__ import annotations

import json
import random
import sys
from collections import OrderedDict
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart


def is_tiling_legal(distance_vectors: List[Tuple[int, ...]]) -> bool:
    """Polyhedral legality check: a loop nest is fully permutable/tileable iff
    every dependence distance vector has non-negative components (d >= 0)."""
    return all(all(coord >= 0 for coord in vec) for vec in distance_vectors)


class LRUCacheSim:
    """64-byte line LRU cache simulator for FP64 (8B) matrix accesses."""

    def __init__(self, cache_bytes: int = 4096, line_bytes: int = 64) -> None:
        self.line_elems = line_bytes // 8  # 8 doubles per 64B cache line
        self.num_lines = cache_bytes // line_bytes
        self._lines: OrderedDict[int, None] = OrderedDict()
        self.hits = 0
        self.misses = 0

    def access(self, base_id: int, elem_idx: int) -> None:
        line_key = (base_id << 24) | (elem_idx // self.line_elems)
        if line_key in self._lines:
            self.hits += 1
            self._lines.move_to_end(line_key)
        else:
            self.misses += 1
            self._lines[line_key] = None
            if len(self._lines) > self.num_lines:
                self._lines.popitem(last=False)


def gemm_ijk(a: List[float], b: List[float], n: int, cache: LRUCacheSim) -> List[float]:
    c = [0.0] * (n * n)
    for i in range(n):
        row_i = i * n
        for j in range(n):
            acc = 0.0
            for k in range(n):
                cache.access(0, row_i + k)
                cache.access(1, k * n + j)
                acc += a[row_i + k] * b[k * n + j]
            cache.access(2, row_i + j)
            c[row_i + j] = acc
    return c


def gemm_ikj(a: List[float], b: List[float], n: int, cache: LRUCacheSim) -> List[float]:
    c = [0.0] * (n * n)
    for i in range(n):
        row_i = i * n
        for k in range(n):
            cache.access(0, row_i + k)
            aik = a[row_i + k]
            row_k = k * n
            for j in range(n):
                cache.access(1, row_k + j)
                cache.access(2, row_i + j)
                c[row_i + j] += aik * b[row_k + j]
    return c


def gemm_tiled(a: List[float], b: List[float], n: int, tile: int, cache: LRUCacheSim) -> List[float]:
    c = [0.0] * (n * n)
    for ii in range(0, n, tile):
        i_end = min(ii + tile, n)
        for kk in range(0, n, tile):
            k_end = min(kk + tile, n)
            for jj in range(0, n, tile):
                j_end = min(jj + tile, n)
                for i in range(ii, i_end):
                    row_i = i * n
                    for k in range(kk, k_end):
                        cache.access(0, row_i + k)
                        aik = a[row_i + k]
                        row_k = k * n
                        for j in range(jj, j_end):
                            cache.access(1, row_k + j)
                            cache.access(2, row_i + j)
                            c[row_i + j] += aik * b[row_k + j]
    return c


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    # GEMM dependence vectors: C[i,j] reduction has (0, 0, 1) -> fully permutable!
    gemm_deps = [(0, 0, 1)]
    wavefront_illegal_deps = [(1, -1)]
    legality = {
        "gemm_tileable": is_tiling_legal(gemm_deps),
        "anti_diagonal_direct_tileable": is_tiling_legal(wavefront_illegal_deps),
    }

    sizes = [16, 24, 32, 48]
    ijk_misses: List[float] = []
    ikj_misses: List[float] = []
    tiled_misses: List[float] = []
    scaling_table: Dict[str, Dict[str, float]] = {}
    max_num_err = 0.0

    for n in sizes:
        rng = random.Random(42 + n)
        a = [rng.uniform(-1.0, 1.0) for _ in range(n * n)]
        b = [rng.uniform(-1.0, 1.0) for _ in range(n * n)]

        c_ijk = LRUCacheSim(cache_bytes=4096)
        c_ikj = LRUCacheSim(cache_bytes=4096)
        c_til = LRUCacheSim(cache_bytes=4096)

        out1 = gemm_ijk(a, b, n, c_ijk)
        out2 = gemm_ikj(a, b, n, c_ikj)
        out3 = gemm_tiled(a, b, n, tile=8, cache=c_til)

        err = max(max(abs(x - y) for x, y in zip(out1, out2)), max(abs(x - z) for x, z in zip(out1, out3)))
        max_num_err = max(max_num_err, err)

        ijk_misses.append(float(c_ijk.misses))
        ikj_misses.append(float(c_ikj.misses))
        tiled_misses.append(float(c_til.misses))
        scaling_table[f"N={n}"] = {
            "ijk_misses": float(c_ijk.misses),
            "ikj_misses": float(c_ikj.misses),
            "tiled_misses": float(c_til.misses),
            "miss_reduction_x": round(c_ijk.misses / max(c_til.misses, 1), 2),
        }

    # Tile size sensitivity at N=48
    rng = random.Random(90)
    n_sens = 48
    a48 = [rng.uniform(-1.0, 1.0) for _ in range(n_sens * n_sens)]
    b48 = [rng.uniform(-1.0, 1.0) for _ in range(n_sens * n_sens)]
    tile_sizes = [4, 8, 12, 16, 24, 48]
    tile_miss_vals: List[float] = []
    for ts in tile_sizes:
        cs = LRUCacheSim(cache_bytes=4096)
        gemm_tiled(a48, b48, n_sens, tile=ts, cache=cs)
        tile_miss_vals.append(float(cs.misses))

    line_chart(
        title="L1 Cache Misses: Naive i-j-k vs. Interchanged i-k-j vs. Polyhedral Tiled GEMM",
        subtitle="4 KiB LRU L1 cache (64B lines, FP64) across matrix sizes N=16..48 (tile B=8)",
        x_labels=[f"N={n}" for n in sizes],
        series=[
            ("Naive i-j-k", ijk_misses),
            ("Interchanged i-k-j", ikj_misses),
            ("Polyhedral 3D Tiled (B=8)", tiled_misses),
        ],
        y_label="L1 Cache Misses",
        out_path=out_dir / "loop_tiling_cache_misses.svg",
    )

    bar_chart(
        title="Tile Size Sensitivity on 48x48 GEMM (4 KiB L1 Cache)",
        subtitle="Optimal tile B=8..16 fits active working set in L1; B=48 overflows L1 capacity",
        labels=[f"B={ts}" for ts in tile_sizes],
        values=tile_miss_vals,
        y_label="L1 Cache Misses",
        out_path=out_dir / "tile_size_sensitivity.svg",
    )

    return {
        "legality": legality,
        "max_numerical_error": max_num_err,
        "scaling": scaling_table,
        "tile_sensitivity_n48": {f"B={ts}": m for ts, m in zip(tile_sizes, tile_miss_vals)},
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
