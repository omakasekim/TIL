#!/usr/bin/env python3
"""Year 4 Module 19: Probabilistic Data Structures — HyperLogLog (HLL) & Count-Min Sketch (CMS).

Implements from scratch (pure Python stdlib):
1. HyperLogLog (HLL) distinct cardinality estimator with 64-bit Blake2b hashing,
   p-bit register indexing (m = 2^p registers), leading-zero rank (rho), harmonic
   mean aggregation, and small-range LinearCounting bias correction.
2. Count-Min Sketch (CMS) with pairwise-independent universal hash functions and
   Conservative Update (CU) variant for heavy-hitter frequency estimation on a
   Zipfian stream.
3. Benchmarks accuracy (relative error vs. exact set/Counter) and memory footprint
   savings across precision p in {6, 8, 10, 12}.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


class HyperLogLog:
    """HyperLogLog distinct element counter with LinearCounting small-range correction."""

    def __init__(self, p: int = 10) -> None:
        assert 4 <= p <= 16
        self.p = p
        self.m = 1 << p
        self.registers = bytearray(self.m)
        if self.m == 16:
            self.alpha = 0.673
        elif self.m == 32:
            self.alpha = 0.697
        elif self.m == 64:
            self.alpha = 0.709
        else:
            self.alpha = 0.7213 / (1.0 + 1.079 / self.m)

    def _hash64(self, item: str) -> int:
        digest = hashlib.blake2b(item.encode("utf-8"), digest_size=8).digest()
        return int.from_bytes(digest, "big")

    def add(self, item: str) -> None:
        h = self._hash64(item)
        idx = h >> (64 - self.p)
        rem = h & ((1 << (64 - self.p)) - 1)
        # Position of leftmost 1-bit in the remaining (64 - p) bits (1-indexed)
        if rem == 0:
            rho = (64 - self.p) + 1
        else:
            rho = (64 - self.p) - rem.bit_length() + 1
        if rho > self.registers[idx]:
            self.registers[idx] = rho

    def estimate(self) -> float:
        inv_sum = sum(2.0 ** (-r) for r in self.registers)
        raw = self.alpha * (self.m ** 2) / inv_sum
        zeros = self.registers.count(0)
        if raw <= 2.5 * self.m and zeros > 0:
            return self.m * math.log(self.m / zeros)
        return raw

    def memory_bytes(self) -> int:
        return self.m  # 1 byte per register (or 6 bits packed)


class CountMinSketch:
    """Count-Min Sketch with optional Conservative Update for lower overestimation."""

    PRIME = 2_147_483_647  # Mersenne prime 2^31 - 1

    def __init__(self, width: int = 256, depth: int = 4, conservative: bool = False, seed: int = 42) -> None:
        self.width = width
        self.depth = depth
        self.conservative = conservative
        rng = random.Random(seed)
        self.hashes: List[Tuple[int, int]] = [
            (rng.randrange(1, self.PRIME), rng.randrange(0, self.PRIME))
            for _ in range(depth)
        ]
        self.table: List[List[int]] = [[0] * width for _ in range(depth)]

    def _idx(self, row: int, key_int: int) -> int:
        a, b = self.hashes[row]
        return ((a * key_int + b) % self.PRIME) % self.width

    def _key_int(self, key: str) -> int:
        return int.from_bytes(hashlib.blake2b(key.encode("utf-8"), digest_size=4).digest(), "big")

    def add(self, key: str, count: int = 1) -> None:
        ki = self._key_int(key)
        indices = [self._idx(r, ki) for r in range(self.depth)]
        if self.conservative:
            cur_min = min(self.table[r][indices[r]] for r in range(self.depth))
            target = cur_min + count
            for r in range(self.depth):
                if self.table[r][indices[r]] < target:
                    self.table[r][indices[r]] = target
        else:
            for r in range(self.depth):
                self.table[r][indices[r]] += count

    def query(self, key: str) -> int:
        ki = self._key_int(key)
        return min(self.table[r][self._idx(r, ki)] for r in range(self.depth))


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. HyperLogLog precision sweep on 25,000 distinct items
    n_distinct = 25_000
    items = [f"user_{i}" for i in range(n_distinct)]
    ps = [6, 8, 10, 12]
    hll_rows: List[Dict[str, object]] = []
    hll_errs: List[float] = []
    hll_theo: List[float] = []

    for p in ps:
        hll = HyperLogLog(p=p)
        for it in items:
            hll.add(it)
        est = hll.estimate()
        err_pct = round(abs(est - n_distinct) / n_distinct * 100.0, 2)
        theo_pct = round((1.04 / math.sqrt(1 << p)) * 100.0, 2)
        hll_errs.append(err_pct)
        hll_theo.append(theo_pct)
        hll_rows.append(
            {
                "p": p,
                "registers": 1 << p,
                "memory_bytes": hll.memory_bytes(),
                "estimate": round(est, 1),
                "rel_error_pct": err_pct,
                "theoretical_rse_pct": theo_pct,
            }
        )

    grouped_bar_chart(
        title="HyperLogLog Error vs. Precision p (25,000 Distinct Elements)",
        subtitle="One hash function, so one draw per p: p=8 happens to be worst; typical errors are the theoretical bars",
        categories=[f"p={p} ({1 << p}B)" for p in ps],
        series=[
            ("Measured Error (%)", hll_errs),
            ("Theoretical 1.04/sqrt(m) (%)", hll_theo),
        ],
        y_label="Relative Error (%)",
        out_path=out_dir / "hll_precision_error.svg",
    )

    # 2. Count-Min Sketch: Standard vs. Conservative Update on Zipfian stream (12,000 events, 1,500 keys)
    rng = random.Random(42)
    vocab = [f"key_{i}" for i in range(1500)]
    weights = [1.0 / ((i + 1) ** 1.05) for i in range(len(vocab))]
    stream = rng.choices(vocab, weights=weights, k=12_000)

    exact_counts = Counter(stream)
    cms_std = CountMinSketch(width=256, depth=4, conservative=False, seed=42)
    cms_cu = CountMinSketch(width=256, depth=4, conservative=True, seed=42)
    for k in stream:
        cms_std.add(k)
        cms_cu.add(k)

    # Measure mean absolute overestimation error on top-20 heavy hitters and tail keys
    top20 = [k for k, _ in exact_counts.most_common(20)]
    tail50 = vocab[500:550]

    std_top_err = round(sum(cms_std.query(k) - exact_counts[k] for k in top20) / len(top20), 2)
    cu_top_err = round(sum(cms_cu.query(k) - exact_counts[k] for k in top20) / len(top20), 2)
    std_tail_err = round(sum(cms_std.query(k) - exact_counts[k] for k in tail50) / len(tail50), 2)
    cu_tail_err = round(sum(cms_cu.query(k) - exact_counts[k] for k in tail50) / len(tail50), 2)

    grouped_bar_chart(
        title="Count-Min Sketch Overestimation Error: Standard vs. Conservative Update",
        subtitle=f"12,000 Zipfian events in 256x4 sketch (4 KB): tail error {std_tail_err} -> {cu_tail_err}, heavy hitters {std_top_err} -> {cu_top_err}",
        categories=["Top-20 Heavy Hitters", "Mid/Tail Keys (500–549)"],
        series=[
            ("Standard CMS Mean Error", [std_top_err, std_tail_err]),
            ("Conservative Update Mean Error", [cu_top_err, cu_tail_err]),
        ],
        y_label="Mean Overestimation Error (counts, lower is better)",
        out_path=out_dir / "cms_conservative_update.svg",
    )

    return {
        "hll_25k": hll_rows,
        "cms_12k_zipf": {
            "standard_top20_mae": std_top_err,
            "conservative_top20_mae": cu_top_err,
            "standard_tail_mae": std_tail_err,
            "conservative_tail_mae": cu_tail_err,
        },
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
