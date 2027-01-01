#!/usr/bin/env python3
"""Masters-Y1 Module 20: Streaming Algorithms — Reservoir Sampling, Misra-Gries & Count-Min Sketch.

Implements and benchmarks three sublinear-memory single-pass streaming algorithms
over a Zipfian (s = 1.2) stream of 40,000 events across 5,000 distinct keys:
1. Vitter's Algorithm R (Reservoir Sampling): exact uniform k-item sample in O(k)
   space without knowing stream length N in advance.
2. Misra-Gries Heavy Hitters: deterministic O(k) counters capturing every item with
   frequency > N/k and guaranteed additive error <= N/k.
3. Count-Min Sketch: probabilistic d x w hash sketch with O((1/eps) log(1/delta))
   memory, never underestimating true frequency.
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


# ---------------------------------------------------------------------------
# 1. Reservoir Sampling (Algorithm R)
# ---------------------------------------------------------------------------

class ReservoirSampler:
    def __init__(self, k: int, seed: int = 42) -> None:
        self.k = k
        self.rng = random.Random(seed)
        self.reservoir: List[int] = []
        self.seen = 0

    def add(self, item: int) -> None:
        self.seen += 1
        if len(self.reservoir) < self.k:
            self.reservoir.append(item)
        else:
            j = self.rng.randrange(self.seen)
            if j < self.k:
                self.reservoir[j] = item


# ---------------------------------------------------------------------------
# 2. Misra-Gries Heavy Hitters (Deterministic O(k) Space)
# ---------------------------------------------------------------------------

class MisraGries:
    def __init__(self, k: int) -> None:
        self.k = k
        self.counters: Dict[int, int] = {}

    def add(self, item: int) -> None:
        if item in self.counters:
            self.counters[item] += 1
        elif len(self.counters) < self.k - 1:
            self.counters[item] = 1
        else:
            to_del = []
            for key in self.counters:
                self.counters[key] -= 1
                if self.counters[key] == 0:
                    to_del.append(key)
            for key in to_del:
                del self.counters[key]

    def estimate(self, item: int) -> int:
        return self.counters.get(item, 0)


# ---------------------------------------------------------------------------
# 3. Count-Min Sketch (Probabilistic d x w Space)
# ---------------------------------------------------------------------------

class CountMinSketch:
    def __init__(self, width: int, depth: int, seed: int = 42) -> None:
        self.width = width
        self.depth = depth
        self.table: List[List[int]] = [[0] * width for _ in range(depth)]
        # Pairwise-independent hashes (a_i * x + b_i) mod P mod width. Each a_i must be drawn
        # from the whole range below P: with small ones the product never wraps around P,
        # and keys that collide in one row collide in every row.
        self._prime = (1 << 61) - 1
        rng = random.Random(seed)
        self._salts = [(rng.randrange(1, self._prime), rng.randrange(self._prime)) for _ in range(depth)]

    def _hash(self, item: int, row: int) -> int:
        a, b = self._salts[row]
        return ((a * item + b) % self._prime) % self.width

    def add(self, item: int, count: int = 1) -> None:
        for r in range(self.depth):
            self.table[r][self._hash(item, r)] += count

    def estimate(self, item: int) -> int:
        return min(self.table[r][self._hash(item, r)] for r in range(self.depth))


def generate_zipf_stream(n_events: int = 40_000, vocab: int = 3000, s: float = 1.2, seed: int = 42) -> List[int]:
    rng = random.Random(seed)
    weights = [1.0 / ((i + 1) ** s) for i in range(vocab)]
    # Precompute CDF for fast binary-search sampling
    total = sum(weights)
    cdf: List[float] = []
    acc = 0.0
    for w in weights:
        acc += w / total
        cdf.append(acc)

    import bisect
    return [bisect.bisect_left(cdf, rng.random()) for _ in range(n_events)]


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    stream = generate_zipf_stream(n_events=40_000, vocab=3000, s=1.2, seed=42)
    exact = Counter(stream)
    top5 = [k for k, _ in exact.most_common(5)]

    mg_small = MisraGries(k=64)
    mg_large = MisraGries(k=256)
    cms_small = CountMinSketch(width=128, depth=4)
    cms_large = CountMinSketch(width=512, depth=4)
    res_sampler = ReservoirSampler(k=500, seed=42)

    for x in stream:
        mg_small.add(x)
        mg_large.add(x)
        cms_small.add(x)
        cms_large.add(x)
        res_sampler.add(x)

    def mean_rel_err(estimator: object) -> float:
        errs = [
            abs(estimator.estimate(k) - exact[k]) / exact[k] * 100.0  # type: ignore[attr-defined]
            for k in top5
        ]
        return round(sum(errs) / len(errs), 2)

    err_mg_s = mean_rel_err(mg_small)
    err_mg_l = mean_rel_err(mg_large)
    err_cms_s = mean_rel_err(cms_small)
    err_cms_l = mean_rel_err(cms_large)

    # Reservoir top-1 frequency accuracy check
    res_top0_pct = round(res_sampler.reservoir.count(top5[0]) / len(res_sampler.reservoir) * 100.0, 2)
    exact_top0_pct = round(exact[top5[0]] / len(stream) * 100.0, 2)

    grouped_bar_chart(
        title="Top-5 Heavy-Hitter Mean Relative Error (%) on 40K Zipfian Stream",
        subtitle="Misra-Gries underestimates by <= N/k; Count-Min Sketch overestimates due to hash collisions",
        categories=["Compact Budget", "Generous Budget"],
        series=[
            ("Misra-Gries (k=64 / 256)", [err_mg_s, err_mg_l]),
            ("Count-Min Sketch (128x4 / 512x4)", [err_cms_s, err_cms_l]),
        ],
        y_label="Mean Relative Error (%)",
        out_path=out_dir / "streaming_heavy_hitter_error.svg",
    )

    # Memory footprint (KiB): exact dict (~64B/entry) vs MG (24B/counter) vs CMS (4B/cell) vs Reservoir (8B/slot)
    mem_exact_kb = round((len(exact) * 64) / 1024.0, 2)
    mem_mg_kb = round((256 * 24) / 1024.0, 2)
    mem_cms_kb = round((512 * 4 * 4) / 1024.0, 2)
    mem_res_kb = round((500 * 8) / 1024.0, 2)

    bar_chart(
        title=f"Streaming Data Structure Memory Footprint ({len(exact):,} Distinct Keys, 40K Events)",
        subtitle=f"Sublinear sketches need {mem_exact_kb / mem_cms_kb:.1f}x to {mem_exact_kb / mem_res_kb:.1f}x less memory than exact hash-table counting",
        labels=["Exact HashMap", "Count-Min (512x4)", "Misra-Gries (k=256)", "Reservoir (k=500)"],
        values=[mem_exact_kb, mem_cms_kb, mem_mg_kb, mem_res_kb],
        y_label="Memory Footprint (KiB)",
        out_path=out_dir / "streaming_memory_footprint.svg",
        colors=["#f43f5e", "#f59e0b", "#38bdf8", "#34d399"],
    )

    return {
        "stream_events": len(stream),
        "distinct_keys": len(exact),
        "top5_mean_rel_error_pct": {
            "misra_gries_k64": err_mg_s,
            "misra_gries_k256": err_mg_l,
            "cms_128x4": err_cms_s,
            "cms_512x4": err_cms_l,
        },
        "reservoir_top0_freq_pct": {"exact": exact_top0_pct, "reservoir_k500": res_top0_pct},
        "memory_kb": {
            "exact_hashmap": mem_exact_kb,
            "cms_512x4": mem_cms_kb,
            "misra_gries_k256": mem_mg_kb,
            "reservoir_k500": mem_res_kb,
        },
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
