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
   m-nonzero sparse polynomial of size N = 2^k in O(m + sqrt(N)) operations rather
   than O(N) for a dense MLE.

The verifier receives the claimed reads in the clear; the polynomial commitments and the
grand-product argument that hide and shrink them in the full protocols are not modelled.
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


def fs_pair(tag: str, *claims: Sequence[object]) -> Tuple[int, int]:
    """Derive (gamma, tau) from the statement and everything the prover has claimed.

    If a claim were left out, it could be chosen after the challenges are known, and the
    fingerprints could be made to match.
    """
    h = hashlib.sha256(tag.encode())
    for claim in claims:
        h.update(b"|" + repr(list(claim)).encode())
    d = h.digest()
    g = int.from_bytes(d[:8], "big") % (MOD - 2) + 2
    t = int.from_bytes(d[8:16], "big") % (MOD - 2) + 2
    return g, t


Read = Tuple[int, int]  # (value, timestamp) the prover claims for one table read


def check_reads(
    table: Sequence[int], addrs: Sequence[int], reads: Sequence[Read], finals: Sequence[int], gamma: int, tau: int
) -> bool:
    """Offline memory check Init * WS == RS * Final for read-only `table`."""
    if len(reads) != len(addrs) or len(finals) != len(table):
        return False
    if any(not (0 <= v < MOD and 0 <= t < MOD) for v, t in reads):
        return False  # v + MOD would have the same fingerprint as v
    init = [(a, v, 0) for a, v in enumerate(table)]
    rs = [(a, v, t) for a, (v, t) in zip(addrs, reads)]
    ws = [(a, v, t + 1) for a, v, t in rs]
    final = [(a, v, t) for (a, v), t in zip(enumerate(table), finals)]
    lhs = rs_fingerprint(init, gamma, tau) * rs_fingerprint(ws, gamma, tau)
    rhs = rs_fingerprint(rs, gamma, tau) * rs_fingerprint(final, gamma, tau)
    return (lhs - rhs) % MOD == 0


def read_table(table: Sequence[int], addrs: Sequence[int]) -> Tuple[List[Read], List[int]]:
    """Honest prover: read `table` at `addrs`, returning timestamped reads and final counts."""
    counts = [0] * len(table)
    reads: List[Read] = []
    for a in addrs:
        reads.append((table[a], counts[a]))
        counts[a] += 1
    return reads, counts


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


@dataclass
class LassoProof:
    outputs: List[int]  # claimed x ^ y per query
    reads: List[List[Read]]  # per subtable, one read per query
    finals: List[List[int]]  # per subtable, final access counts


def _chunk_addresses(chunk_bits: int, chunk_idx: int, queries: Sequence[Tuple[int, int]]) -> List[int]:
    shift, mask = chunk_idx * chunk_bits, (1 << chunk_bits) - 1
    return [(((x >> shift) & mask) << chunk_bits) | ((y >> shift) & mask) for x, y in queries]


def lasso_prove_xor(word_bits: int, chunk_bits: int, queries: Sequence[Tuple[int, int]]) -> LassoProof:
    subtable = build_xor_subtable(chunk_bits)
    opened = [read_table(subtable, _chunk_addresses(chunk_bits, c, queries)) for c in range(word_bits // chunk_bits)]
    return LassoProof([x ^ y for x, y in queries], [r for r, _ in opened], [f for _, f in opened])


def lasso_verify_xor(word_bits: int, chunk_bits: int, queries: Sequence[Tuple[int, int]], proof: LassoProof) -> bool:
    """Check that the reads recombine to the claimed outputs and that each read is in the subtable."""
    c = word_bits // chunk_bits
    if len(proof.outputs) != len(queries) or len(proof.reads) != c or len(proof.finals) != c:
        return False
    if any(not (0 <= x < 1 << word_bits and 0 <= y < 1 << word_bits) for x, y in queries):
        return False
    subtable = build_xor_subtable(chunk_bits)
    gamma, tau = fs_pair(f"lasso-{word_bits}-{chunk_bits}", queries, proof.outputs, *proof.reads, *proof.finals)
    for chunk_idx, (reads, finals) in enumerate(zip(proof.reads, proof.finals)):
        addrs = _chunk_addresses(chunk_bits, chunk_idx, queries)
        if not check_reads(subtable, addrs, reads, finals, gamma, tau):
            return False
    return all(
        out == sum(reads[q][0] << (i * chunk_bits) for i, reads in enumerate(proof.reads))
        for q, out in enumerate(proof.outputs)
    )


def lasso_prove_and_verify_xor(
    word_bits: int,
    chunk_bits: int,
    queries: Sequence[Tuple[int, int]],
    tamper_read: bool = False,
) -> LassoProofStats:
    """Prove m lookups into a (2*word_bits)-input XOR table via Lasso decomposition.

    With `tamper_read` the prover lies about the first output and adjusts the matching read,
    so that only the memory check can expose it.
    """
    assert word_bits % chunk_bits == 0
    t0 = time.perf_counter()
    c = word_bits // chunk_bits
    sub_size = 1 << (2 * chunk_bits)
    proof = lasso_prove_xor(word_bits, chunk_bits, queries)
    if tamper_read:
        val, ts = proof.reads[0][0]
        proof.reads[0][0] = (val ^ 1, ts)
        proof.outputs[0] ^= 1
    verified = lasso_verify_xor(word_bits, chunk_bits, queries, proof)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    # By formula: m*c (value, timestamp) pairs + c*sub_size final counts, NOT 2^(2*word_bits)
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
        verified=verified,
        elapsed_ms=round(elapsed_ms, 3),
    )


@dataclass
class SparkProof:
    value: int  # claimed evaluation of the sparse polynomial
    reads_hi: List[Read]
    finals_hi: List[int]
    reads_lo: List[Read]
    finals_lo: List[int]


def _eq_table(r_vec: Sequence[int]) -> List[int]:
    tbl = [1]
    for ri in r_vec:
        om = (1 - ri) % MOD
        tbl = [w for v in tbl for w in ((v * om) % MOD, (v * ri) % MOD)]
    return tbl


def _spark_split(log_n: int, entries: Sequence[Tuple[int, int]]) -> Tuple[int, List[int], List[int]]:
    """Number of high variables, and the half-table addresses of every nonzero index."""
    lo_bits = log_n - log_n // 2
    return log_n // 2, [idx >> lo_bits for idx, _ in entries], [idx & ((1 << lo_bits) - 1) for idx, _ in entries]


def spark_prove(log_n: int, entries: Sequence[Tuple[int, int]], point: Sequence[int]) -> SparkProof:
    half, hi, lo = _spark_split(log_n, entries)
    reads_hi, finals_hi = read_table(_eq_table(point[:half]), hi)
    reads_lo, finals_lo = read_table(_eq_table(point[half:]), lo)
    value = sum(val * eh * el for (_, val), (eh, _), (el, _) in zip(entries, reads_hi, reads_lo)) % MOD
    return SparkProof(value, reads_hi, finals_hi, reads_lo, finals_lo)


def spark_verify(log_n: int, entries: Sequence[Tuple[int, int]], point: Sequence[int], proof: SparkProof) -> bool:
    """Check both half-table reads and recombine them, in O(m + sqrt(N)) work."""
    half, hi, lo = _spark_split(log_n, entries)
    gamma, tau = fs_pair(
        f"spark-{log_n}-{proof.value}", entries, point, proof.reads_hi, proof.finals_hi, proof.reads_lo, proof.finals_lo
    )
    if not check_reads(_eq_table(point[:half]), hi, proof.reads_hi, proof.finals_hi, gamma, tau):
        return False
    if not check_reads(_eq_table(point[half:]), lo, proof.reads_lo, proof.finals_lo, gamma, tau):
        return False
    terms = zip(entries, proof.reads_hi, proof.reads_lo)
    return proof.value == sum(val * eh * el for (_, val), (eh, _), (el, _) in terms) % MOD


def spark_sparse_mle_eval(
    log_n: int,
    nonzero_entries: Sequence[Tuple[int, int]],
    point: Sequence[int],
) -> Tuple[int, int, bool]:
    """Spark sparse multilinear polynomial evaluation with offline memory checks.

    Decomposes eq(r, idx) into hi/lo half-tables of size sqrt(N) = 2^(log_n // 2),
    evaluates sum_{(idx, val)} val * eq_hi(idx_hi) * eq_lo(idx_lo), and verifies
    memory-checking fingerprints on both half-tables in O(m + sqrt(N)) work.
    Returns (value, work by formula, accepted).
    """
    assert len(point) == log_n
    proof = spark_prove(log_n, nonzero_entries, point)
    spark_work = len(proof.finals_hi) + len(proof.finals_lo) + 2 * len(nonzero_entries)
    return proof.value, spark_work, spark_verify(log_n, nonzero_entries, point, proof)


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
