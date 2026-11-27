#!/usr/bin/env python3
"""Jolt/Lasso Lookup Argument & Spark Sparse Polynomial Commitment Simulator.

Implements:
1. Lasso Decomposable Table Lookups (e.g., 16-bit XOR decomposed into c=4
   4-bit subtables of size 256 instead of committing to a 2^32 full table).
2. Offline Memory Checking via Reed-Solomon multiset fingerprinting (gamma, tau)
   proving every read matches an initialized subtable entry with read/write
   timestamp consistency, paying O(m) prover work for m lookups regardless of
   table size N.
3. Spark Sparse Multilinear Polynomial Evaluation: proves evaluation of an
   m-nonzero sparse polynomial of size N = 2^k in O(m) prover operations rather
   than O(N) dense MLE commitment.
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart

MOD = (1 << 31) - 1  # 2147483647


def rs_fingerprint(entries: Sequence[Tuple[int, int, int]], gamma: int, tau: int) -> int:
    """Reed-Solomon multiset hash: prod (a + gamma*v + gamma^2*t - tau) mod MOD."""
    g2 = (gamma * gamma) % MOD
    acc = 1
    for a, v, t in entries:
        term = (a + gamma * v + g2 * t - tau) % MOD
        acc = (acc * term) % MOD
    return acc


def fs_pair(tag: str) -> Tuple[int, int]:
    d = hashlib.sha256(tag.encode()).digest()
    g = int.from_bytes(d[:4], "big") % (MOD - 2) + 2
    t = int.from_bytes(d[4:8], "big") % (MOD - 2) + 2
    return g, t


def build_xor_subtable(chunk_bits: int) -> List[int]:
    """Build 2^(2*chunk_bits) XOR subtable mapping (x_chunk << chunk_bits | y_chunk) -> x ^ y."""
    side = 1 << chunk_bits
    table = [0] * (side * side)
    for x in range(side):
        for y in range(side):
            table[(x << chunk_bits) | y] = x ^ y
    return table


@dataclass
class LassoProofStats:
    word_bits: int
    chunk_bits: int
    num_subtables: int
    subtable_size: int
    full_table_size: int
    num_lookups: int
    prover_commits: int
    naive_table_commits: int
    verified: bool
    elapsed_ms: float


def lasso_prove_and_verify_xor(
    word_bits: int,
    chunk_bits: int,
    queries: Sequence[Tuple[int, int]],
    tamper_read: bool = False,
) -> LassoProofStats:
    """Prove m lookups into a (2*word_bits)-input XOR table via Lasso decomposition."""
    assert word_bits % chunk_bits == 0
    t0 = time.perf_counter()
    c = word_bits // chunk_bits
    mask = (1 << chunk_bits) - 1
    subtable = build_xor_subtable(chunk_bits)
    sub_size = len(subtable)

    # Decompose each (x, y) into c subtable indices and run offline memory checking per subtable
    # Memory checking invariant: Init * WS == RS * Final
    gamma, tau = fs_pair(f"lasso-{word_bits}-{chunk_bits}-{len(queries)}")
    all_ok = True
    prover_ops = 0

    for chunk_idx in range(c):
        shift = chunk_idx * chunk_bits
        # Initial memory state: (addr, val, ts=0) for touched/all entries
        timestamps = [0] * sub_size
        init_set = [(addr, subtable[addr], 0) for addr in range(sub_size)]
        read_set: List[Tuple[int, int, int]] = []
        write_set: List[Tuple[int, int, int]] = []

        for q_idx, (x, y) in enumerate(queries):
            xc = (x >> shift) & mask
            yc = (y >> shift) & mask
            addr = (xc << chunk_bits) | yc
            val = subtable[addr]
            if tamper_read and chunk_idx == 0 and q_idx == 0:
                val = (val + 1) % (1 << chunk_bits)
            ts = timestamps[addr]
            read_set.append((addr, val, ts))
            new_ts = ts + 1
            write_set.append((addr, val, new_ts))
            timestamps[addr] = new_ts
            prover_ops += 1

        final_set = [(addr, subtable[addr], timestamps[addr]) for addr in range(sub_size)]

        lhs = (rs_fingerprint(init_set, gamma, tau) * rs_fingerprint(write_set, gamma, tau)) % MOD
        rhs = (rs_fingerprint(read_set, gamma, tau) * rs_fingerprint(final_set, gamma, tau)) % MOD
        if lhs != rhs:
            all_ok = False

    # Recombine chunk outputs and verify against full word XOR
    if all_ok:
        for x, y in queries:
            recombined = 0
            for chunk_idx in range(c):
                shift = chunk_idx * chunk_bits
                xc = (x >> shift) & mask
                yc = (y >> shift) & mask
                recombined |= subtable[(xc << chunk_bits) | yc] << shift
            if recombined != (x ^ y):
                all_ok = False
                break

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    # Prover commits only to m*c read/write tuples + c*sub_size final counts, NOT 2^(2*word_bits)
    prover_commits = len(queries) * c * 2 + c * sub_size
    naive_commits = 1 << (2 * word_bits)
    return LassoProofStats(
        word_bits=word_bits,
        chunk_bits=chunk_bits,
        num_subtables=c,
        subtable_size=sub_size,
        full_table_size=naive_commits,
        num_lookups=len(queries),
        prover_commits=prover_commits,
        naive_table_commits=naive_commits,
        verified=all_ok,
        elapsed_ms=round(elapsed_ms, 3),
    )


def spark_sparse_mle_eval(
    log_n: int,
    nonzero_entries: Sequence[Tuple[int, int]],
    point: Sequence[int],
) -> Tuple[int, int, bool]:
    """Spark sparse multilinear polynomial evaluation using O(m) offline memory checks.

    Decomposes eq(r, idx) into hi/lo half-tables of size sqrt(N) = 2^(log_n // 2),
    evaluates sum_{(idx, val)} val * eq_hi(idx_hi) * eq_lo(idx_lo), and verifies
    memory-checking fingerprints on both half-tables in O(m + sqrt(N)) work.
    """
    assert len(point) == log_n
    half_bits = log_n // 2
    lo_bits = log_n - half_bits
    r_hi = point[:half_bits]
    r_lo = point[half_bits:]

    def eq_table(r_vec: Sequence[int]) -> List[int]:
        tbl = [1]
        for ri in r_vec:
            om = (1 - ri) % MOD
            nxt = []
            for v in tbl:
                nxt.append((v * om) % MOD)
                nxt.append((v * ri) % MOD)
            tbl = nxt
        return tbl

    tbl_hi = eq_table(r_hi)
    tbl_lo = eq_table(r_lo)
    lo_mask = (1 << lo_bits) - 1

    # Memory check both sqrt(N) tables while accumulating sparse MLE evaluation
    ts_hi = [0] * len(tbl_hi)
    ts_lo = [0] * len(tbl_lo)
    rs_hi: List[Tuple[int, int, int]] = []
    ws_hi: List[Tuple[int, int, int]] = []
    rs_lo: List[Tuple[int, int, int]] = []
    ws_lo: List[Tuple[int, int, int]] = []

    eval_sum = 0
    for idx, val in nonzero_entries:
        hi = idx >> lo_bits
        lo = idx & lo_mask
        eh = tbl_hi[hi]
        el = tbl_lo[lo]
        eval_sum = (eval_sum + val * eh * el) % MOD

        rs_hi.append((hi, eh, ts_hi[hi]))
        ts_hi[hi] += 1
        ws_hi.append((hi, eh, ts_hi[hi]))

        rs_lo.append((lo, el, ts_lo[lo]))
        ts_lo[lo] += 1
        ws_lo.append((lo, el, ts_lo[lo]))

    gamma, tau = fs_pair(f"spark-{log_n}-{len(nonzero_entries)}")
    init_hi = [(i, tbl_hi[i], 0) for i in range(len(tbl_hi))]
    fin_hi = [(i, tbl_hi[i], ts_hi[i]) for i in range(len(tbl_hi))]
    init_lo = [(i, tbl_lo[i], 0) for i in range(len(tbl_lo))]
    fin_lo = [(i, tbl_lo[i], ts_lo[i]) for i in range(len(tbl_lo))]

    ok_hi = (rs_fingerprint(init_hi, gamma, tau) * rs_fingerprint(ws_hi, gamma, tau)) % MOD == (
        rs_fingerprint(rs_hi, gamma, tau) * rs_fingerprint(fin_hi, gamma, tau)
    ) % MOD
    ok_lo = (rs_fingerprint(init_lo, gamma, tau) * rs_fingerprint(ws_lo, gamma, tau)) % MOD == (
        rs_fingerprint(rs_lo, gamma, tau) * rs_fingerprint(fin_lo, gamma, tau)
    ) % MOD

    spark_work = len(tbl_hi) + len(tbl_lo) + 2 * len(nonzero_entries)
    return eval_sum, spark_work, (ok_hi and ok_lo)


def dense_mle_eval_direct(log_n: int, nonzero_entries: Sequence[Tuple[int, int]], point: Sequence[int]) -> int:
    """Reference evaluation using direct eq_mle per entry (for correctness check)."""
    total = 0
    for idx, val in nonzero_entries:
        eq = 1
        for bit_pos in range(log_n):
            bit = (idx >> (log_n - 1 - bit_pos)) & 1
            ri = point[bit_pos]
            eq = (eq * (ri if bit else (1 - ri))) % MOD
        total = (total + val * eq) % MOD
    return total


def run_benchmarks() -> Dict[str, object]:
    rng = random.Random(2026)

    # 1. Lasso decomposition scaling across word bit-widths (8, 12, 16, 20 bits) with 4-bit chunks
    lasso_rows: List[Dict[str, object]] = []
    for bits in (8, 12, 16, 20):
        queries = [(rng.randrange(1 << bits), rng.randrange(1 << bits)) for _ in range(128)]
        st = lasso_prove_and_verify_xor(word_bits=bits, chunk_bits=4, queries=queries)
        assert st.verified
        lasso_rows.append(
            {
                "word_bits": bits,
                "num_subtables": st.num_subtables,
                "prover_commits": st.prover_commits,
                "full_table_log2": 2 * bits,
                "elapsed_ms": st.elapsed_ms,
            }
        )

    # Soundness test: tampered read fails offline memory checking
    tampered = lasso_prove_and_verify_xor(8, 4, [(17, 42), (99, 13)], tamper_read=True)
    assert not tampered.verified

    # 2. Spark sparse polynomial evaluation vs Dense O(N) across log_n in {10, 12, 14, 16} with m=64 nonzeros
    spark_rows: List[Dict[str, object]] = []
    for log_n in (10, 12, 14, 16):
        n = 1 << log_n
        m = 64
        indices = rng.sample(range(n), m)
        entries = [(idx, rng.randrange(1, 1000)) for idx in indices]
        point = [rng.randrange(1, MOD) for _ in range(log_n)]
        val_spark, spark_work, mem_ok = spark_sparse_mle_eval(log_n, entries, point)
        val_ref = dense_mle_eval_direct(log_n, entries, point)
        assert mem_ok and val_spark == val_ref
        spark_rows.append(
            {
                "log_n": log_n,
                "dense_work": n,
                "spark_work": spark_work,
                "speedup_x": round(n / spark_work, 2),
            }
        )

    return {
        "lasso_rows": lasso_rows,
        "spark_rows": spark_rows,
        "tampered_rejected": not tampered.verified,
    }


def main() -> None:
    res = run_benchmarks()
    out_dir = Path(__file__).parent / "charts"

    grouped_bar_chart(
        title="Spark Sparse MLE vs. Dense MLE Prover Work (m = 64 nonzeros)",
        subtitle="O(m + sqrt(N)) memory-checked Spark commitments vs. O(N) dense commitment work",
        categories=[f"N=2^{r['log_n']}" for r in res["spark_rows"]],
        series=[
            ("Spark O(m+sqrt(N))", [r["spark_work"] for r in res["spark_rows"]]),
            ("Dense O(N)", [r["dense_work"] for r in res["spark_rows"]]),
        ],
        y_label="Prover Field Ops / Commits",
        out_path=out_dir / "spark_vs_dense_work.svg",
    )

    bar_chart(
        title="Lasso Prover Commitments Across Word Sizes (128 XOR Lookups)",
        subtitle="Linear O(c * m) scaling with 4-bit subtables (vs. 2^40 full table at 20-bit words)",
        labels=[f"{r['word_bits']}-bit (c={r['num_subtables']})" for r in res["lasso_rows"]],
        values=[r["prover_commits"] for r in res["lasso_rows"]],
        y_label="Committed Field Elements",
        out_path=out_dir / "lasso_prover_commits.svg",
    )

    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
