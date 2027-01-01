#!/usr/bin/env python3
"""Year 4 Module 18: Search Engines — Compressed Inverted Index (VByte) & Skip Pointers.

Implements from scratch:
1. Delta-encoded Variable-Byte (VByte) integer compression for sorted postings lists
   with exact lossless encode/decode round-trip verification.
2. Skip-pointer augmented postings lists (stride = floor(sqrt(L))) for fast
   conjunctive (`AND`) boolean intersection.
3. Benchmark comparing:
   - Storage size: Raw 32-bit int array vs. Delta + VByte compressed postings.
   - Query work: Linear two-pointer merge vs. Skip-pointer intersection across
     varying selectivity ratios (4:1 to 400:1 posting list length skew).
"""

from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


def vbyte_encode_gaps(doc_ids: List[int]) -> bytes:
    """Delta-encode sorted doc_ids and compress each gap with 7-bit VByte."""
    out = bytearray()
    prev = 0
    for doc_id in doc_ids:
        gap = doc_id - prev
        assert gap >= 0
        prev = doc_id
        while gap >= 0x80:
            out.append((gap & 0x7F) | 0x80)
            gap >>= 7
        out.append(gap)
    return bytes(out)


def vbyte_decode_gaps(data: bytes) -> List[int]:
    """Decode Delta + VByte stream back into exact sorted doc_ids."""
    doc_ids: List[int] = []
    prev = 0
    val = 0
    shift = 0
    for byte in data:
        val |= (byte & 0x7F) << shift
        if byte & 0x80:
            shift += 7
        else:
            prev += val
            doc_ids.append(prev)
            val = 0
            shift = 0
    return doc_ids


class SkipPostingsList:
    """Sorted postings list augmented with evenly spaced sqrt(N) skip pointers."""

    def __init__(self, doc_ids: List[int]) -> None:
        self.docs = doc_ids
        self.n = len(doc_ids)
        self.stride = max(2, int(math.sqrt(self.n)))
        self.skips: Dict[int, int] = {
            i: min(i + self.stride, self.n - 1)
            for i in range(0, self.n - 1, self.stride)
        }


def intersect_linear(a: List[int], b: List[int]) -> Tuple[List[int], int]:
    """Standard O(|a| + |b|) two-pointer merge intersection."""
    i = j = 0
    comps = 0
    out: List[int] = []
    while i < len(a) and j < len(b):
        comps += 1
        if a[i] == b[j]:
            out.append(a[i])
            i += 1
            j += 1
        elif a[i] < b[j]:
            i += 1
        else:
            j += 1
    return out, comps


def intersect_with_skips(a: SkipPostingsList, b: SkipPostingsList) -> Tuple[List[int], int]:
    """Skip-pointer accelerated intersection leaping over non-matching blocks.

    Every docID comparison is counted, including the probe of a skip target that turns
    out to be too far, so a list too dense to skip costs more than the linear merge.
    """
    i = j = 0
    comps = 0
    out: List[int] = []
    ad, bd = a.docs, b.docs
    while i < a.n and j < b.n:
        comps += 1
        if ad[i] == bd[j]:
            out.append(ad[i])
            i += 1
            j += 1
        elif ad[i] < bd[j]:
            start = i
            while i in a.skips:
                comps += 1
                if ad[a.skips[i]] > bd[j]:
                    break
                i = a.skips[i]
            if i == start:
                i += 1
        else:
            start = j
            while j in b.skips:
                comps += 1
                if bd[b.skips[j]] > ad[i]:
                    break
                j = b.skips[j]
            if j == start:
                j += 1
    return out, comps


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    rng = random.Random(42)
    universe = 100_000

    # 1. Compression benchmark across dense, medium, and sparse postings lists
    sizes = [20_000, 5_000, 1_000, 200]
    comp_rows: List[Dict[str, object]] = []
    raw_kb: List[float] = []
    vbyte_kb: List[float] = []

    postings_map: Dict[int, List[int]] = {}
    for sz in sizes:
        docs = sorted(rng.sample(range(universe), sz))
        postings_map[sz] = docs
        enc = vbyte_encode_gaps(docs)
        assert vbyte_decode_gaps(enc) == docs
        raw_bytes = sz * 4
        ratio = round(raw_bytes / len(enc), 2)
        raw_kb.append(round(raw_bytes / 1024.0, 2))
        vbyte_kb.append(round(len(enc) / 1024.0, 2))
        comp_rows.append(
            {
                "postings_len": sz,
                "raw_bytes": raw_bytes,
                "vbyte_bytes": len(enc),
                "compression_x": ratio,
            }
        )

    grouped_bar_chart(
        title="Inverted Index Postings Storage: Raw int32 vs. Delta + VByte",
        subtitle="100K document universe: smaller gaps in dense lists compress nearly 4x with lossless VByte",
        categories=[f"L={s}" for s in sizes],
        series=[
            ("Raw int32 (KB)", raw_kb),
            ("Delta + VByte (KB)", vbyte_kb),
        ],
        y_label="Storage Size (KB, lower is better)",
        out_path=out_dir / "vbyte_index_compression.svg",
    )

    # 2. Intersection benchmark: intersect dense L=20,000 list with skewed rare lists
    dense = SkipPostingsList(postings_map[20_000])
    skew_targets = [5_000, 1_000, 200, 50]
    lin_comps: List[float] = []
    skip_comps: List[float] = []
    query_rows: List[Dict[str, object]] = []

    for r_sz in skew_targets:
        rare_docs = postings_map.get(r_sz) or sorted(rng.sample(range(universe), r_sz))
        rare = SkipPostingsList(rare_docs)
        out_lin, c_lin = intersect_linear(dense.docs, rare.docs)
        out_sk, c_sk = intersect_with_skips(dense, rare)
        assert out_lin == out_sk
        lin_comps.append(float(c_lin))
        skip_comps.append(float(c_sk))
        query_rows.append(
            {
                "skew": f"20K ∩ {r_sz}",
                "matches": len(out_lin),
                "linear_comps": c_lin,
                "skip_comps": c_sk,
                "speedup_x": round(c_lin / max(c_sk, 1), 2),
            }
        )

    grouped_bar_chart(
        title="Boolean AND Intersection Comparisons: Linear Merge vs. Skip Pointers",
        subtitle="Skip pointers (stride=sqrt(L)) skip cold blocks on skewed rare-term queries",
        categories=[str(r["skew"]) for r in query_rows],
        series=[
            ("Linear Merge Comparisons", lin_comps),
            ("Skip-Pointer Comparisons", skip_comps),
        ],
        y_label="DocID Comparisons (lower is better)",
        out_path=out_dir / "skip_pointer_intersection.svg",
    )

    return {"compression": comp_rows, "intersections": query_rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
