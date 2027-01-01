#!/usr/bin/env python3
"""PhD Year 2: Lookup Arguments (Plookup vs LogUp / Logarithmic Derivatives).

Implements both major ZK lookup protocols over prime field F_P:
1. Plookup (Gabizon-Williamson):
   - Sorts concatenated vector s = sort_t(f || t) in table order
   - Verifies grand-product identity with Fiat-Shamir challenges (beta, gamma)
2. LogUp (Haböck):
   - Counts table multiplicities m_j without sorting
   - Verifies fractional sum identity: sum_i 1/(alpha + f_i) == sum_j m_j/(alpha + t_j)
   - Supports batched multi-column lookups: all columns share one multiplicity vector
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

from scripts.svg_charts import grouped_bar_chart, line_chart

P = 2_147_483_647  # Mersenne prime 2^31 - 1


def inv_mod(x: int) -> int:
    x %= P
    if x == 0:
        raise ZeroDivisionError("Cannot invert 0 in F_P")
    return pow(x, P - 2, P)


def batch_invert(values: Sequence[int]) -> Tuple[List[int], int]:
    """Montgomery's trick: invert n field elements with 1 inversion and 3(n-1) multiplications.

    Returns (inverses, field_mul_count).
    """
    n = len(values)
    if n == 0:
        return [], 0
    prefix = [0] * n
    prefix[0] = values[0] % P
    muls = 0
    for i in range(1, n):
        prefix[i] = (prefix[i - 1] * values[i]) % P
        muls += 1
    inv_total = inv_mod(prefix[-1])
    out = [0] * n
    for i in range(n - 1, 0, -1):
        out[i] = (inv_total * prefix[i - 1]) % P
        inv_total = (inv_total * values[i]) % P
        muls += 2
    out[0] = inv_total
    return out, muls


def fiat_shamir_scalars(tag: str, data: Sequence[int], count: int) -> List[int]:
    h = hashlib.sha256(tag.encode())
    for v in data:
        h.update(str(v % P).encode() + b",")
    out: List[int] = []
    seed = h.digest()
    for i in range(count):
        d = hashlib.sha256(seed + i.to_bytes(4, "big")).digest()
        out.append((int.from_bytes(d, "big") % (P - 2)) + 2)
    return out


# ---------------------------------------------------------------------------
# 1. Plookup Protocol
# ---------------------------------------------------------------------------

@dataclass
class PlookupProof:
    sorted_s: List[int]
    beta: int
    gamma: int
    lhs_product: int
    rhs_product: int
    prover_field_ops: int
    sort_comparisons: int


def plookup_prove(f: Sequence[int], t: Sequence[int]) -> PlookupProof:
    """Construct a Plookup argument proving every element of f is contained in table t."""
    pos_map = {val: idx for idx, val in enumerate(t)}
    combined = list(f) + list(t)
    # Track comparison count for sorting (n+d) elements by table order
    # Elements not in table get placed at the end (dishonest prover case)
    max_pos = len(t)
    n_comb = len(combined)
    # Deterministic merge sort to count exact comparisons
    comparisons = 0

    def merge_sort(arr: List[int]) -> List[int]:
        nonlocal comparisons
        if len(arr) <= 1:
            return arr
        mid = len(arr) // 2
        left = merge_sort(arr[:mid])
        right = merge_sort(arr[mid:])
        merged: List[int] = []
        i = j = 0
        while i < len(left) and j < len(right):
            comparisons += 1
            if pos_map.get(left[i], max_pos) <= pos_map.get(right[j], max_pos):
                merged.append(left[i])
                i += 1
            else:
                merged.append(right[j])
                j += 1
        merged.extend(left[i:])
        merged.extend(right[j:])
        return merged

    s = merge_sort(combined)
    beta, gamma = fiat_shamir_scalars("plookup", list(f) + list(t) + s, 2)
    one_plus_beta = (1 + beta) % P
    gamma_scaled = (gamma * one_plus_beta) % P

    ops = 1  # gamma * (1 + beta)
    # LHS = (1 + beta)^n * prod_{i=0..n-1} (gamma + f_i) * prod_{j=0..d-2} (gamma(1+beta) + t_j + beta*t_{j+1})
    lhs = pow(one_plus_beta, len(f), P)
    for fi in f:
        lhs = (lhs * (gamma + fi)) % P
        ops += 1
    for j in range(len(t) - 1):
        term = (gamma_scaled + t[j] + beta * t[j + 1]) % P
        lhs = (lhs * term) % P
        ops += 2

    # RHS = prod_{k=0..n+d-2} (gamma(1+beta) + s_k + beta*s_{k+1})
    rhs = 1
    for k in range(n_comb - 1):
        term = (gamma_scaled + s[k] + beta * s[k + 1]) % P
        rhs = (rhs * term) % P
        ops += 2

    return PlookupProof(
        sorted_s=s,
        beta=beta,
        gamma=gamma,
        lhs_product=lhs,
        rhs_product=rhs,
        prover_field_ops=ops,
        sort_comparisons=comparisons,
    )


def plookup_verify(f: Sequence[int], t: Sequence[int], proof: PlookupProof) -> bool:
    if len(proof.sorted_s) != len(f) + len(t):
        return False
    beta, gamma = fiat_shamir_scalars("plookup", list(f) + list(t) + proof.sorted_s, 2)
    if beta != proof.beta or gamma != proof.gamma:
        return False
    one_plus_beta = (1 + beta) % P
    gamma_scaled = (gamma * one_plus_beta) % P
    lhs = pow(one_plus_beta, len(f), P)
    for fi in f:
        lhs = (lhs * (gamma + fi)) % P
    for j in range(len(t) - 1):
        lhs = (lhs * (gamma_scaled + t[j] + beta * t[j + 1])) % P
    rhs = 1
    for k in range(len(proof.sorted_s) - 1):
        rhs = (rhs * (gamma_scaled + proof.sorted_s[k] + beta * proof.sorted_s[k + 1])) % P
    return lhs == rhs and lhs == proof.lhs_product and rhs == proof.rhs_product


# ---------------------------------------------------------------------------
# 2. LogUp Protocol (Logarithmic Derivative Lookup + Multi-Column Batching)
# ---------------------------------------------------------------------------

@dataclass
class LogUpProof:
    multiplicities: List[int]
    alpha: int
    lhs_sum: int
    rhs_sum: int
    prover_field_ops: int
    inversions: int


def logup_prove(
    columns: Sequence[Sequence[int]],
    table: Sequence[int],
    override_multiplicities: Sequence[int] | None = None,
) -> LogUpProof:
    """Prove all witness columns' entries lie in `table` using LogUp fractional sums.

    Multiple lookup columns share a single table multiplicity vector m_j!
    Identity: sum_{col} sum_i 1/(alpha + f_{col, i}) == sum_j m_j / (alpha + t_j)
    """
    idx_map = {val: idx for idx, val in enumerate(table)}
    if override_multiplicities is not None:
        m = list(override_multiplicities)
    else:
        m = [0] * len(table)
        for col in columns:
            for val in col:
                if val in idx_map:
                    m[idx_map[val]] += 1

    flat_f = [v for col in columns for v in col]
    alpha = fiat_shamir_scalars("logup", flat_f + list(table) + m, 1)[0]

    # Batch invert all (alpha + f_i) and (alpha + t_j) using Montgomery's trick (1 inversion!)
    denoms_f = [(alpha + v) % P for v in flat_f]
    denoms_t = [(alpha + v) % P for v in table]
    all_invs, batch_muls = batch_invert(denoms_f + denoms_t)
    invs_f = all_invs[: len(denoms_f)]
    invs_t = all_invs[len(denoms_f) :]

    lhs = sum(invs_f) % P
    rhs = 0
    ops = batch_muls
    for mj, inv_tj in zip(m, invs_t):
        if mj:
            rhs = (rhs + mj * inv_tj) % P
            ops += 1

    return LogUpProof(
        multiplicities=m,
        alpha=alpha,
        lhs_sum=lhs,
        rhs_sum=rhs,
        prover_field_ops=ops,
        inversions=1,
    )


def logup_verify(
    columns: Sequence[Sequence[int]],
    table: Sequence[int],
    proof: LogUpProof,
) -> bool:
    if len(proof.multiplicities) != len(table):
        return False
    flat_f = [v for col in columns for v in col]
    alpha = fiat_shamir_scalars("logup", flat_f + list(table) + proof.multiplicities, 1)[0]
    if alpha != proof.alpha:
        return False
    lhs = sum(inv_mod(alpha + v) for v in flat_f) % P
    rhs = sum((mj * inv_mod(alpha + tj)) % P for mj, tj in zip(proof.multiplicities, table)) % P
    return lhs == rhs and lhs == proof.lhs_sum and rhs == proof.rhs_sum


def run_benchmarks() -> Dict[str, object]:
    rng = random.Random(2026)
    sizes = [16, 32, 64, 128, 256]
    single_col_rows: List[Dict[str, object]] = []

    for n in sizes:
        table = list(range(1, n + 1))
        witness = [rng.choice(table) for _ in range(n)]

        t0 = time.perf_counter()
        p_proof = plookup_prove(witness, table)
        p_ms = (time.perf_counter() - t0) * 1000.0
        assert plookup_verify(witness, table, p_proof)

        t1 = time.perf_counter()
        l_proof = logup_prove([witness], table)
        l_ms = (time.perf_counter() - t1) * 1000.0
        assert logup_verify([witness], table, l_proof)

        single_col_rows.append(
            {
                "n": n,
                "plookup_total_ops": p_proof.prover_field_ops + p_proof.sort_comparisons,
                "plookup_field_ops": p_proof.prover_field_ops,
                "plookup_sort_cmps": p_proof.sort_comparisons,
                "logup_field_ops": l_proof.prover_field_ops,
                "plookup_ms": round(p_ms, 3),
                "logup_ms": round(l_ms, 3),
            }
        )

    # Multi-column batching benchmark: k columns sharing a table of size 128
    col_counts = [1, 2, 4, 8]
    table_128 = list(range(1, 129))
    multi_col_rows: List[Dict[str, object]] = []
    for k in col_counts:
        cols = [[rng.choice(table_128) for _ in range(64)] for _ in range(k)]
        # Plookup must run k separate sorted arguments (or pay k * table_size)
        p_ops = 0
        for col in cols:
            pr = plookup_prove(col, table_128)
            assert plookup_verify(col, table_128, pr)
            p_ops += pr.prover_field_ops + pr.sort_comparisons
        l_pr = logup_prove(cols, table_128)
        assert logup_verify(cols, table_128, l_pr)
        multi_col_rows.append(
            {
                "columns": k,
                "plookup_ops": p_ops,
                "logup_ops": l_pr.prover_field_ops,
                "reduction_ratio": round(p_ops / max(l_pr.prover_field_ops, 1), 2),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="Plookup vs LogUp Prover Work (Single Lookup Column)",
        subtitle="Total prover operations (field muls + Plookup sort comparisons) vs table/witness size N",
        x_labels=[f"N={r['n']}" for r in single_col_rows],
        series=[
            ("Plookup (Sort + Grand Product)", [float(r["plookup_total_ops"]) for r in single_col_rows]),
            ("LogUp (Batch-Inv Multiplicities)", [float(r["logup_field_ops"]) for r in single_col_rows]),
        ],
        y_label="Prover Operations",
        out_path=charts_dir / "lookup_prover_ops.svg",
    )

    grouped_bar_chart(
        title="Multi-Column Lookup Batching (Table Size = 128, 64 Lookups/Col)",
        subtitle="LogUp amortizes table terms across k columns via a single multiplicity vector",
        categories=[f"k={r['columns']} cols" for r in multi_col_rows],
        series=[
            ("Plookup (k instances)", [float(r["plookup_ops"]) for r in multi_col_rows]),
            ("LogUp (Batched)", [float(r["logup_ops"]) for r in multi_col_rows]),
        ],
        y_label="Total Prover Ops",
        out_path=charts_dir / "lookup_multi_table_scaling.svg",
    )

    return {
        "field_prime": P,
        "single_column": single_col_rows,
        "multi_column": multi_col_rows,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
