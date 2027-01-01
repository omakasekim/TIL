#!/usr/bin/env python3
"""Year 4 Module 09: Parallel Computing — Amdahl's Law, Gustafson's Law & MapReduce.

Implements:
1. Analytical parallel speedup calculators:
   - Amdahl's Law (strong scaling, fixed problem size): S(P) = 1 / (s + (1 - s) / P)
   - Gustafson's Law (weak scaling, scaled problem size): S(P) = P - s * (P - 1)
   - Amdahl with a communication cost that grows with every extra processor
     (shuffle/barrier overhead): S(P) = 1 / (s + (1 - s) / P + c * (P - 1))
2. Genuine deterministic MapReduce engine (Map -> Optional Combiner -> Hash Partition
   Shuffle -> Sort -> Reduce) executing word-frequency aggregation over a synthetic
   Zipfian document corpus, measuring exact shuffle key-value reduction from combiners.
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
from collections import defaultdict
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart


def amdahl_speedup(serial_frac: float, procs: int) -> float:
    return 1.0 / (serial_frac + (1.0 - serial_frac) / procs)


def gustafson_speedup(serial_frac: float, procs: int) -> float:
    return procs - serial_frac * (procs - 1)


def communication_penalized_speedup(serial_frac: float, procs: int, comm_frac: float) -> float:
    """Amdahl speedup when each extra processor adds comm_frac of the serial run time.

    It peaks near P = sqrt((1 - s) / c) and falls afterwards.
    """
    return 1.0 / (serial_frac + (1.0 - serial_frac) / procs + comm_frac * (procs - 1))


class MapReduceEngine:
    """Deterministic MapReduce engine with hash partitioning and optional local combiner."""

    def __init__(self, num_reducers: int = 4) -> None:
        self.num_reducers = num_reducers

    def _partition(self, key: str) -> int:
        h = int(hashlib.blake2b(key.encode("utf-8"), digest_size=4).hexdigest(), 16)
        return h % self.num_reducers

    def run(
        self,
        shards: List[List[str]],
        mapper: Callable[[str], Iterable[Tuple[str, int]]],
        reducer: Callable[[str, List[int]], int],
        use_combiner: bool = False,
    ) -> Tuple[Dict[str, int], Dict[str, int]]:
        shuffle_buckets: List[Dict[str, List[int]]] = [defaultdict(list) for _ in range(self.num_reducers)]
        map_emitted = 0
        shuffle_records = 0

        for shard in shards:
            local_acc: Dict[str, List[int]] = defaultdict(list)
            for doc in shard:
                for k, v in mapper(doc):
                    map_emitted += 1
                    if use_combiner:
                        local_acc[k].append(v)
                    else:
                        p = self._partition(k)
                        shuffle_buckets[p][k].append(v)
                        shuffle_records += 1
            if use_combiner:
                for k, vals in local_acc.items():
                    combined_val = reducer(k, vals)
                    p = self._partition(k)
                    shuffle_buckets[p][k].append(combined_val)
                    shuffle_records += 1

        output: Dict[str, int] = {}
        partition_loads: List[int] = []
        for bucket in shuffle_buckets:
            load = 0
            for k in sorted(bucket.keys()):
                vals = bucket[k]
                load += len(vals)
                output[k] = reducer(k, vals)
            partition_loads.append(load)

        stats = {
            "map_emitted": map_emitted,
            "shuffle_records": shuffle_records,
            "max_reducer_load": max(partition_loads) if partition_loads else 0,
            "min_reducer_load": min(partition_loads) if partition_loads else 0,
        }
        return output, stats


def make_zipf_corpus(n_shards: int = 8, docs_per_shard: int = 25, seed: int = 42) -> List[List[str]]:
    rng = random.Random(seed)
    vocab = [f"term_{i}" for i in range(60)]
    weights = [1.0 / ((i + 1) ** 1.1) for i in range(len(vocab))]
    shards: List[List[str]] = []
    for _ in range(n_shards):
        shard = [" ".join(rng.choices(vocab, weights=weights, k=20)) for _ in range(docs_per_shard)]
        shards.append(shard)
    return shards


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    cores = [1, 2, 4, 8, 16, 32, 64]
    am_5 = [round(amdahl_speedup(0.05, p), 2) for p in cores]
    am_10 = [round(amdahl_speedup(0.10, p), 2) for p in cores]
    am_10_comm = [round(communication_penalized_speedup(0.10, p, 0.002), 2) for p in cores]
    gu_10 = [round(gustafson_speedup(0.10, p), 2) for p in cores]

    line_chart(
        title="Parallel Scaling: Amdahl's Law (Strong) vs. Gustafson's Law (Weak)",
        subtitle="10% serial fraction caps Amdahl at 10x regardless of core count; Gustafson scales linearly",
        x_labels=[f"{p}P" for p in cores],
        series=[
            ("Gustafson (s=10%)", gu_10),
            ("Amdahl (s=5%)", am_5),
            ("Amdahl (s=10%)", am_10),
            ("Amdahl (s=10%) + 0.2% Comm/Core", am_10_comm),
        ],
        y_label="Speedup (x)",
        out_path=out_dir / "amdahl_vs_gustafson.svg",
    )

    shards = make_zipf_corpus(n_shards=8, docs_per_shard=25, seed=42)
    engine = MapReduceEngine(num_reducers=4)

    def wc_map(doc: str) -> Iterable[Tuple[str, int]]:
        for tok in doc.split():
            yield tok, 1

    def wc_reduce(key: str, vals: List[int]) -> int:
        _ = key
        return sum(vals)

    out_no_comb, stats_no_comb = engine.run(shards, wc_map, wc_reduce, use_combiner=False)
    out_comb, stats_comb = engine.run(shards, wc_map, wc_reduce, use_combiner=True)
    assert out_no_comb == out_comb

    reduction_ratio = round(stats_no_comb["shuffle_records"] / max(stats_comb["shuffle_records"], 1), 2)
    bar_chart(
        title="MapReduce Network Shuffle Volume: Without vs. With Local Combiner",
        subtitle=f"8 map shards x 25 docs (4,000 word emissions): combiner cuts shuffle records by {reduction_ratio}x",
        labels=["Map Emitted", "Shuffle (No Combiner)", "Shuffle (With Combiner)"],
        values=[
            float(stats_no_comb["map_emitted"]),
            float(stats_no_comb["shuffle_records"]),
            float(stats_comb["shuffle_records"]),
        ],
        y_label="Key-Value Records Transferred",
        out_path=out_dir / "mapreduce_combiner_shuffle.svg",
        colors=["#38bdf8", "#f43f5e", "#34d399"],
    )

    return {
        "scaling": {
            "cores": cores,
            "amdahl_5pct": am_5,
            "amdahl_10pct": am_10,
            "amdahl_10pct_comm": am_10_comm,
            "gustafson_10pct": gu_10,
        },
        "mapreduce": {
            "no_combiner": stats_no_comb,
            "with_combiner": stats_comb,
            "shuffle_reduction_x": reduction_ratio,
            "unique_terms": len(out_comb),
        },
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
