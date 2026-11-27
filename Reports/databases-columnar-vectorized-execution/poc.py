#!/usr/bin/env python3
"""Masters-Y1 Module 11: Columnar Storage & Vectorized Query Execution.

Implements and benchmarks:
1. Row-Oriented Volcano (Tuple-at-a-Time) Iterator Model: virtual `next()` call per row.
2. Columnar Vectorized Batch Execution: processes batches of 1024 values using tight
   column loops, selection vectors, and late materialization.
3. Columnar Compression: Raw Row-Store vs. Uncompressed Columnar vs. Dictionary + RLE
   encoding on low-cardinality sorted/grouped analytical columns.
"""

from __future__ import annotations

import json
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterator, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


@dataclass(frozen=True)
class Row:
    region_id: int
    category: str
    qty: int
    price: float
    discount: float


@dataclass
class ColumnarTable:
    region_id: List[int]
    category: List[str]
    qty: List[int]
    price: List[float]
    discount: List[float]

    @property
    def num_rows(self) -> int:
        return len(self.region_id)


CATEGORIES = ("ELECTRONICS", "APPAREL", "GROCERY", "HOME", "BOOKS", "SPORTS")


def generate_dataset(num_rows: int, seed: int = 42) -> Tuple[List[Row], ColumnarTable]:
    rng = random.Random(seed)
    rows: List[Row] = []
    c_reg: List[int] = []
    c_cat: List[str] = []
    c_qty: List[int] = []
    c_prc: List[float] = []
    c_dsc: List[float] = []

    # Sort/cluster by region_id and category to reflect real OLAP partition ordering
    for i in range(num_rows):
        reg = (i * 8) // max(1, num_rows)  # 8 regions, contiguous runs
        cat = CATEGORIES[(i * len(CATEGORIES)) // max(1, num_rows)]
        qty = rng.randint(1, 20)
        prc = round(rng.uniform(5.0, 200.0), 2)
        dsc = round(rng.choice([0.0, 0.05, 0.10, 0.15, 0.20]), 2)
        rows.append(Row(reg, cat, qty, prc, dsc))
        c_reg.append(reg)
        c_cat.append(cat)
        c_qty.append(qty)
        c_prc.append(prc)
        c_dsc.append(dsc)

    return rows, ColumnarTable(c_reg, c_cat, c_qty, c_prc, c_dsc)


# ---------------------------------------------------------------------------
# 1. Volcano Tuple-at-a-Time Engine
# ---------------------------------------------------------------------------

class VolcanoScan:
    def __init__(self, rows: List[Row]) -> None:
        self.rows = rows
        self.calls = 0

    def __iter__(self) -> Iterator[Row]:
        for r in self.rows:
            self.calls += 1
            yield r


class VolcanoFilter:
    def __init__(self, child: VolcanoScan, target_region: int, min_qty: int) -> None:
        self.child = child
        self.target_region = target_region
        self.min_qty = min_qty
        self.calls = 0

    def __iter__(self) -> Iterator[Row]:
        for r in self.child:
            self.calls += 1
            if r.region_id == self.target_region and r.qty >= self.min_qty:
                yield r


def run_volcano_query(rows: List[Row], target_region: int = 3, min_qty: int = 10) -> Tuple[float, int, float]:
    """SELECT SUM(qty * price * (1 - discount)) WHERE region_id = target AND qty >= min_qty."""
    t0 = time.perf_counter()
    scan = VolcanoScan(rows)
    filt = VolcanoFilter(scan, target_region, min_qty)
    total = 0.0
    agg_calls = 0
    for r in filt:
        agg_calls += 1
        total += r.qty * r.price * (1.0 - r.discount)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return round(total, 4), scan.calls + filt.calls + agg_calls, round(elapsed_ms, 3)


# ---------------------------------------------------------------------------
# 2. Vectorized Columnar Batch Engine (Late Materialization + Selection Vector)
# ---------------------------------------------------------------------------

def run_vectorized_query(
    table: ColumnarTable,
    target_region: int = 3,
    min_qty: int = 10,
    batch_size: int = 1024,
) -> Tuple[float, int, float]:
    t0 = time.perf_counter()
    n = table.num_rows
    reg_col = table.region_id
    qty_col = table.qty
    prc_col = table.price
    dsc_col = table.discount

    total = 0.0
    operator_calls = 0

    for start in range(0, n, batch_size):
        end = min(start + batch_size, n)
        operator_calls += 3  # 1 scan batch + 1 filter batch + 1 agg batch
        # Build selection vector on filter columns only (late materialization)
        sel = [i for i in range(start, end) if reg_col[i] == target_region and qty_col[i] >= min_qty]
        if not sel:
            continue
        # Only touch price & discount columns for surviving row indices
        batch_sum = 0.0
        for idx in sel:
            batch_sum += qty_col[idx] * prc_col[idx] * (1.0 - dsc_col[idx])
        total += batch_sum

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return round(total, 4), operator_calls, round(elapsed_ms, 3)


# ---------------------------------------------------------------------------
# 3. Columnar Compression (Dictionary + Run-Length Encoding)
# ---------------------------------------------------------------------------

def rle_encode(seq: List[int]) -> List[Tuple[int, int]]:
    if not seq:
        return []
    runs: List[Tuple[int, int]] = []
    cur = seq[0]
    cnt = 1
    for v in seq[1:]:
        if v == cur:
            cnt += 1
        else:
            runs.append((cur, cnt))
            cur = v
            cnt = 1
    runs.append((cur, cnt))
    return runs


def measure_storage_bytes(table: ColumnarTable) -> Dict[str, float]:
    n = table.num_rows
    # Row store: 8B header + 4B reg + 12B avg str + 4B qty + 8B price + 8B discount = 44B/row
    row_store_kb = round((n * 44) / 1024.0, 2)
    # Uncompressed columnar: no per-row header -> 4+12+4+8+8 = 36B/row
    col_raw_kb = round((n * 36) / 1024.0, 2)

    # Compressed columnar:
    # - region_id: RLE (8 bytes per run)
    # - category: Dictionary (len(dict)*12B) + RLE of dict codes (8B per run)
    # - qty: 1-byte bit-packed (values 1..20 fit in 5 bits -> 1B)
    # - price: 4-byte float32 scaled int
    # - discount: 1-byte dictionary code (5 distinct values)
    reg_runs = rle_encode(table.region_id)
    cat_dict = {c: i for i, c in enumerate(sorted(set(table.category)))}
    cat_codes = [cat_dict[c] for c in table.category]
    cat_runs = rle_encode(cat_codes)

    comp_bytes = (
        len(reg_runs) * 8
        + len(cat_dict) * 12 + len(cat_runs) * 8
        + n * 1  # qty
        + n * 4  # price
        + 5 * 8 + n * 1  # discount dict + 1B codes
    )
    col_comp_kb = round(comp_bytes / 1024.0, 2)
    return {
        "row_store_kb": row_store_kb,
        "columnar_raw_kb": col_raw_kb,
        "columnar_compressed_kb": col_comp_kb,
        "compression_ratio": round(row_store_kb / max(col_comp_kb, 1e-6), 2),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    sizes = [10_000, 25_000, 50_000]
    vol_ms, vec_ms = [], []
    vol_calls_k, vec_calls_k = [], []
    exec_table: Dict[str, Dict[str, float]] = {}

    for n in sizes:
        rows, col = generate_dataset(n, seed=42)
        v_sum, v_calls, v_t = run_volcano_query(rows)
        c_sum, c_calls, c_t = run_vectorized_query(col, batch_size=1024)
        assert abs(v_sum - c_sum) < 1e-2, f"Mismatch: {v_sum} vs {c_sum}"
        vol_ms.append(v_t)
        vec_ms.append(c_t)
        vol_calls_k.append(round(v_calls / 1000.0, 2))
        vec_calls_k.append(round(c_calls / 1000.0, 2))
        exec_table[f"{n}_rows"] = {
            "volcano_ms": v_t,
            "vectorized_ms": c_t,
            "speedup_x": round(v_t / max(c_t, 1e-6), 2),
            "volcano_calls": float(v_calls),
            "vectorized_calls": float(c_calls),
        }

    grouped_bar_chart(
        title="Query Execution Latency: Row Volcano vs. Columnar Vectorized (Batch=1024)",
        subtitle="OLAP filter + late-materialization sum over 10K to 50K rows",
        categories=[f"{n // 1000}K Rows" for n in sizes],
        series=[
            ("Volcano Tuple-at-a-Time (ms)", vol_ms),
            ("Vectorized Columnar (ms)", vec_ms),
        ],
        y_label="Execution Time (ms)",
        out_path=out_dir / "vectorized_exec_speedup.svg",
    )

    _, col_50k = generate_dataset(50_000, seed=42)
    storage = measure_storage_bytes(col_50k)
    line_chart(
        title="Storage Footprint Across Table Sizes: Row-Store vs. Compressed Columnar",
        subtitle="Dictionary + RLE encoding reduces analytical storage footprint by ~7x",
        x_labels=[f"{n // 1000}K Rows" for n in sizes],
        series=[
            ("Row-Store (KiB)", [measure_storage_bytes(generate_dataset(n, 42)[1])["row_store_kb"] for n in sizes]),
            ("Columnar Raw (KiB)", [measure_storage_bytes(generate_dataset(n, 42)[1])["columnar_raw_kb"] for n in sizes]),
            ("Columnar Dict+RLE (KiB)", [measure_storage_bytes(generate_dataset(n, 42)[1])["columnar_compressed_kb"] for n in sizes]),
        ],
        y_label="Storage Size (KiB)",
        out_path=out_dir / "columnar_compression_footprint.svg",
    )

    return {
        "execution": exec_table,
        "storage_50k": storage,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
