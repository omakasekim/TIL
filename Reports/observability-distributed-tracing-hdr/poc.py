#!/usr/bin/env python3
"""Year 4 Module 17: Observability — Distributed Tracing (W3C TraceContext) & HDR Histogram.

Implements:
1. W3C TraceContext (`traceparent` = `00-<trace_id>-<span_id>-01`) parser/serializer
   and Distributed Span DAG reconstructor with Critical Path latency attribution.
2. High Dynamic Range (HDR) Histogram using logarithmic buckets with linear sub-buckets
   for bounded-relative-error tail-latency tracking (p50, p95, p99, p99.9) in O(1) memory,
   compared against exact sorting and fixed-size Reservoir Sampling (k=100) under a
   bimodal microservice latency distribution (98.5% fast path, 1.5% tail spikes).
"""

from __future__ import annotations

import json
import math
import random
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart


@dataclass
class Span:
    trace_id: str
    span_id: str
    parent_id: Optional[str]
    service: str
    start_ms: float
    end_ms: float

    @property
    def duration_ms(self) -> float:
        return self.end_ms - self.start_ms

    def to_traceparent(self) -> str:
        return f"00-{self.trace_id}-{self.span_id}-01"


# Lower-case hex only; all-zero trace and span IDs are invalid and checked separately.
_TRACEPARENT = re.compile(r"00-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})")


def parse_traceparent(header: str) -> Tuple[str, str, str]:
    """Parse a version 00 traceparent into (trace_id, span_id, flags), per W3C Trace Context."""
    match = _TRACEPARENT.fullmatch(header.strip())
    if match is None or match[1] == "0" * 32 or match[2] == "0" * 16:
        raise ValueError(f"Invalid W3C traceparent: {header}")
    return match[1], match[2], match[3]


def critical_path_breakdown(spans: List[Span]) -> List[Tuple[str, float]]:
    """Return (service, self time in ms) along the critical path, in start order.

    Walks back from the end of each span: the child that finished last is on the path,
    then the last child that finished before that one started, and so on. Time covered by
    no such child belongs to the span itself, so the self times add up to the root's duration.
    Children are clipped to their parent, since work after the reply does not delay it.
    """
    by_parent: Dict[Optional[str], List[Span]] = {}
    for sp in spans:
        by_parent.setdefault(sp.parent_id, []).append(sp)

    roots = by_parent.get(None, [])
    assert len(roots) == 1
    root = roots[0]

    def walk(node: Span, start: float, end: float) -> List[Tuple[str, float]]:
        cursor = end
        self_ms = 0.0
        below: List[List[Tuple[str, float]]] = []
        children = sorted(by_parent.get(node.span_id, []), key=lambda c: c.end_ms, reverse=True)
        for child in children:
            child_end = min(child.end_ms, end)
            child_start = max(child.start_ms, start)
            if child_end > cursor or child_end <= child_start:
                continue
            self_ms += cursor - child_end
            below.append(walk(child, child_start, child_end))
            cursor = child_start
        self_ms += cursor - start
        path = [(node.service, self_ms)]
        for part in reversed(below):
            path.extend(part)
        return path

    return [(svc, round(ms, 3)) for svc, ms in walk(root, root.start_ms, root.end_ms)]


def compute_critical_path(spans: List[Span]) -> Tuple[List[str], float]:
    """Return the services on the critical path and the end-to-end latency they add up to."""
    breakdown = critical_path_breakdown(spans)
    return [svc for svc, _ in breakdown], round(sum(ms for _, ms in breakdown), 2)


def nearest_rank(pct: float, count: int) -> int:
    """1-based nearest rank ceil(pct/100 * count), safe against float error (99.9% of 1000 is 999)."""
    return max(1, math.ceil(round(pct * count / 100.0, 6)))


class HDRHistogram:
    """Log-linear High Dynamic Range histogram with configurable sub-bucket precision."""

    def __init__(self, max_value: float = 10_000.0, sub_buckets_per_power: int = 128) -> None:
        self.max_value = max_value
        self.sub_buckets = sub_buckets_per_power
        self.counts: Dict[Tuple[int, int], int] = {}
        self.total_count = 0

    def _bucket_index(self, value: float) -> Tuple[int, int]:
        v = max(0.001, min(value, self.max_value))
        exp = int(math.floor(math.log2(v)))
        base = 2.0 ** exp
        frac = (v - base) / base
        sub = min(self.sub_buckets - 1, int(frac * self.sub_buckets))
        return exp, sub

    def _bucket_midpoint(self, exp: int, sub: int) -> float:
        base = 2.0 ** exp
        return base * (1.0 + (sub + 0.5) / self.sub_buckets)

    def record(self, value: float) -> None:
        key = self._bucket_index(value)
        self.counts[key] = self.counts.get(key, 0) + 1
        self.total_count += 1

    def percentile(self, pct: float) -> float:
        if self.total_count == 0:
            return 0.0
        target = nearest_rank(pct, self.total_count)
        acc = 0
        for (exp, sub), cnt in sorted(self.counts.items()):
            acc += cnt
            if acc >= target:
                return round(self._bucket_midpoint(exp, sub), 3)
        last_exp, last_sub = max(self.counts.keys())
        return round(self._bucket_midpoint(last_exp, last_sub), 3)


def exact_percentile(values: List[float], pct: float) -> float:
    s = sorted(values)
    return round(s[nearest_rank(pct, len(s)) - 1], 3)


def reservoir_sample(values: List[float], k: int, seed: int = 42) -> List[float]:
    rng = random.Random(seed)
    res: List[float] = []
    for i, v in enumerate(values):
        if i < k:
            res.append(v)
        else:
            j = rng.randint(0, i)
            if j < k:
                res[j] = v
    return res


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Distributed Trace DAG & Critical Path
    tid = "4bf92f3577b34da6a3ce929d0e0e4736"
    spans = [
        Span(tid, "00f067aa0ba902b7", None, "api-gateway", 0.0, 84.0),
        Span(tid, "1111111111111111", "00f067aa0ba902b7", "auth-svc", 2.0, 14.0),
        Span(tid, "2222222222222222", "00f067aa0ba902b7", "order-svc", 15.0, 80.0),
        Span(tid, "3333333333333333", "2222222222222222", "inventory-cache", 18.0, 26.0),
        Span(tid, "4444444444444444", "2222222222222222", "postgres-primary", 18.0, 76.0),
    ]
    assert parse_traceparent(spans[0].to_traceparent())[0] == tid
    crit_path, crit_ms = compute_critical_path(spans)

    # 2. Bimodal latency stream (10,000 requests: 98.5% ~8-15ms, 1.5% ~180-600ms tail spikes)
    rng = random.Random(42)
    stream: List[float] = []
    hdr = HDRHistogram(max_value=10_000.0, sub_buckets_per_power=128)
    for _ in range(10_000):
        if rng.random() < 0.015:
            lat = rng.uniform(180.0, 600.0)
        else:
            lat = max(1.0, rng.gauss(10.0, 2.2))
        stream.append(lat)
        hdr.record(lat)

    res_sample = reservoir_sample(stream, k=100, seed=42)
    pcts = [50.0, 95.0, 99.0, 99.9]
    exact_vals = [exact_percentile(stream, p) for p in pcts]
    hdr_vals = [hdr.percentile(p) for p in pcts]
    res_vals = [exact_percentile(res_sample, p) for p in pcts]

    hdr_errs = [round(abs(h - e) / max(e, 1e-9) * 100.0, 2) for h, e in zip(hdr_vals, exact_vals)]
    res_errs = [round(abs(r - e) / max(e, 1e-9) * 100.0, 2) for r, e in zip(res_vals, exact_vals)]

    grouped_bar_chart(
        title="Tail Latency Estimation: Exact vs. HDR Histogram vs. Reservoir (k=100)",
        subtitle="10,000 bimodal RPC latencies (1.5% tail spikes); HDR tracks p99.9 within <1% error",
        categories=["p50", "p95", "p99", "p99.9"],
        series=[
            ("Exact (ms)", exact_vals),
            ("HDR Histogram (ms)", hdr_vals),
            ("Reservoir k=100 (ms)", res_vals),
        ],
        y_label="Latency (ms)",
        out_path=out_dir / "hdr_tail_latency_accuracy.svg",
    )

    grouped_bar_chart(
        title="Relative Estimation Error (%): HDR Histogram vs. Reservoir Sampling",
        subtitle="HDR maintains <0.5% relative error across all quantiles using only sparse log-linear buckets",
        categories=["p50", "p95", "p99", "p99.9"],
        series=[
            ("HDR Relative Error (%)", hdr_errs),
            ("Reservoir Relative Error (%)", res_errs),
        ],
        y_label="Relative Error (%, lower is better)",
        out_path=out_dir / "hdr_relative_error.svg",
    )

    return {
        "critical_path": crit_path,
        "critical_path_ms": crit_ms,
        "critical_path_self_ms": [{"service": svc, "self_ms": ms} for svc, ms in critical_path_breakdown(spans)],
        "hdr_buckets_used": len(hdr.counts),
        "quantiles": {
            f"p{p}": {
                "exact_ms": e,
                "hdr_ms": h,
                "reservoir_ms": r,
                "hdr_err_pct": he,
                "reservoir_err_pct": re,
            }
            for p, e, h, r, he, re in zip(pcts, exact_vals, hdr_vals, res_vals, hdr_errs, res_errs)
        },
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
