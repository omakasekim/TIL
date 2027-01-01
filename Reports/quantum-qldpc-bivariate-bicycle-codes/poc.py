#!/usr/bin/env python3
"""Quantum LDPC Bivariate Bicycle (BB) CSS Codes over GF(2).

Implements:
1. Algebraic construction of Bivariate Bicycle (BB) CSS codes from commuting
   cyclic shift matrices x = S_l (x) I_m and y = I_l (x) S_m over GF(2):
     A = x^a1 + y^a2 + y^a3,   B = y^b1 + x^b2 + x^b3
     H_X = [A | B],            H_Z = [B^T | A^T]
2. Exact GF(2) CSS commutativity verification (H_X @ H_Z^T == 0 mod 2) and
   bit-packed Gaussian elimination over GF(2) to compute exact logical qubit
   count k = n - rank(H_X) - rank(H_Z) and encoding rate k / n for benchmark
   BB codes:
     - [[72, 12, 6]]   (l=6, m=6)
     - [[90, 8, 10]]   (l=15, m=3)
     - [[108, 8, 10]]  (l=9, m=6)
     - [[144, 12, 12]] (l=12, m=6, "Gross Code")
3. Physical-qubit overhead comparison against rotated Surface Codes
   (k * (2 * d^2 - 1) data + ancilla qubits for k logical qubits at distance d) and iterative syndrome
   bit-flip decoding simulation across physical error rates p.
"""

from __future__ import annotations

import json
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


def _shift_bitrows(ell: int, m: int, x_pow: int, y_pow: int) -> List[int]:
    """Return ell*m row bitmasks for monomial x^(x_pow) * y^(y_pow) over GF(2)."""
    rows: List[int] = []
    for i in range(ell):
        for j in range(m):
            ti = (i + x_pow) % ell
            tj = (j + y_pow) % m
            col = ti * m + tj
            rows.append(1 << col)
    return rows


def _xor_mats(mats: List[List[int]]) -> List[int]:
    n = len(mats[0])
    out = [0] * n
    for mat in mats:
        for r in range(n):
            out[r] ^= mat[r]
    return out


def _transpose_bitmat(rows: List[int], ncols: int) -> List[int]:
    out = [0] * ncols
    for r, mask in enumerate(rows):
        tmp = mask
        while tmp:
            lsb = tmp & -tmp
            c = lsb.bit_length() - 1
            out[c] |= 1 << r
            tmp ^= lsb
    return out


def gf2_rank(rows: List[int]) -> int:
    """Exact rank over GF(2) via bit-packed Gaussian elimination."""
    return len(gf2_basis(rows))


def gf2_basis(rows: List[int]) -> Dict[int, int]:
    """Row-echelon basis over GF(2), keyed by pivot bit."""
    basis: Dict[int, int] = {}
    for row in rows:
        v = row
        while v:
            piv = v.bit_length() - 1
            if piv in basis:
                v ^= basis[piv]
            else:
                basis[piv] = v
                break
    return basis


def gf2_in_span(basis: Dict[int, int], vec: int) -> bool:
    """True when vec is a GF(2) combination of the basis rows."""
    while vec:
        piv = vec.bit_length() - 1
        if piv not in basis:
            return False
        vec ^= basis[piv]
    return True


@dataclass
class BivariateBicycleCode:
    name: str
    ell: int
    m: int
    a_terms: Tuple[Tuple[int, int], ...]  # (x_pow, y_pow)
    b_terms: Tuple[Tuple[int, int], ...]
    distance: int
    hx_rows: List[int]
    hz_rows: List[int]
    n: int
    k: int
    css_valid: bool

    @classmethod
    def construct(
        cls,
        name: str,
        ell: int,
        m: int,
        a_terms: Tuple[Tuple[int, int], ...],
        b_terms: Tuple[Tuple[int, int], ...],
        distance: int,
    ) -> "BivariateBicycleCode":
        lm = ell * m
        A = _xor_mats([_shift_bitrows(ell, m, xp, yp) for xp, yp in a_terms])
        B = _xor_mats([_shift_bitrows(ell, m, xp, yp) for xp, yp in b_terms])
        At = _transpose_bitmat(A, lm)
        Bt = _transpose_bitmat(B, lm)

        # H_X = [A | B], H_Z = [B^T | A^T]
        hx_rows = [A[r] | (B[r] << lm) for r in range(lm)]
        hz_rows = [Bt[r] | (At[r] << lm) for r in range(lm)]

        # Verify CSS orthogonality: every row of H_X has even overlap with every row of H_Z
        css_valid = True
        for rx in hx_rows:
            for rz in hz_rows:
                if (rx & rz).bit_count() & 1:
                    css_valid = False
                    break
            if not css_valid:
                break

        n = 2 * lm
        rank_x = gf2_rank(hx_rows)
        rank_z = gf2_rank(hz_rows)
        k = n - rank_x - rank_z
        return cls(
            name=name,
            ell=ell,
            m=m,
            a_terms=a_terms,
            b_terms=b_terms,
            distance=distance,
            hx_rows=hx_rows,
            hz_rows=hz_rows,
            n=n,
            k=k,
            css_valid=css_valid,
        )

    def decode_bitflip_z_checks(self, error_mask: int, max_iters: int = 12) -> Tuple[bool, int]:
        """Iterative parallel bit-flip decoder using H_Z checks for X-errors."""
        n = self.n
        est = error_mask
        # Precompute check-to-qubit and qubit-to-check adjacency
        for _ in range(max_iters):
            unsat_checks = [idx for idx, row in enumerate(self.hz_rows) if (row & est).bit_count() & 1]
            if not unsat_checks:
                return True, est
            votes = [0] * n
            for c_idx in unsat_checks:
                tmp = self.hz_rows[c_idx]
                while tmp:
                    lsb = tmp & -tmp
                    q = lsb.bit_length() - 1
                    votes[q] += 1
                    tmp ^= lsb
            max_vote = max(votes)
            if max_vote < 2:
                break
            for q, v in enumerate(votes):
                if v == max_vote:
                    est ^= 1 << q
        # Check if syndrome cleared
        cleared = all(((row & est).bit_count() & 1) == 0 for row in self.hz_rows)
        return cleared, est


def simulate_decoding_error_rate(code: BivariateBicycleCode, phys_p: float, trials: int = 400, seed: int = 42) -> float:
    """Estimate frame error rate under i.i.d. X-error rate phys_p.

    A residual that is a product of X-stabilizers (row space of H_X) acts trivially on
    the code space, so it is a success. Any other residual is a frame error.
    """
    stabilizers = gf2_basis(code.hx_rows)
    rng = random.Random(seed)
    failures = 0
    for _ in range(trials):
        err_mask = 0
        for q in range(code.n):
            if rng.random() < phys_p:
                err_mask |= 1 << q
        cleared, residual = code.decode_bitflip_z_checks(err_mask)
        if not cleared or not gf2_in_span(stabilizers, residual):
            failures += 1
    return round(failures / trials, 4)


def run_benchmark() -> Dict[str, object]:
    t0 = time.perf_counter()
    # Canonical Bivariate Bicycle code specifications: A = x^a1 + y^a2 + y^a3, B = y^b1 + x^b2 + x^b3
    specs = [
        ("BB-72", 6, 6, ((3, 0), (0, 1), (0, 2)), ((0, 3), (1, 0), (2, 0)), 6),
        ("BB-90", 15, 3, ((9, 0), (0, 1), (0, 2)), ((0, 0), (2, 0), (7, 0)), 10),
        ("BB-108", 9, 6, ((3, 0), (0, 1), (0, 2)), ((0, 3), (1, 0), (2, 0)), 10),
        ("BB-144 (Gross)", 12, 6, ((3, 0), (0, 1), (0, 2)), ((0, 3), (1, 0), (2, 0)), 12),
    ]
    codes: List[BivariateBicycleCode] = []
    code_rows: List[Dict[str, object]] = []
    for name, ell, m, a_t, b_t, dist in specs:
        code = BivariateBicycleCode.construct(name, ell, m, a_t, b_t, dist)
        codes.append(code)
        # Rotated surface code needs k * (2 * d^2 - 1) total physical qubits (data + ancilla)
        # vs BB code needs 2 * n total physical qubits (n data + n ancilla)
        bb_total_phys = 2 * code.n
        surface_total_phys = code.k * (2 * (dist * dist) - 1)
        code_rows.append(
            {
                "name": name,
                "params": f"[[{code.n}, {code.k}, {dist}]]",
                "n": code.n,
                "k": code.k,
                "d": dist,
                "rate": round(code.k / code.n, 4),
                "css_valid": code.css_valid,
                "bb_total_qubits": bb_total_phys,
                "surface_total_qubits": surface_total_phys,
                "qubit_savings_x": round(surface_total_phys / bb_total_phys, 2),
            }
        )

    # Syndrome decoding sweep on BB-72 and BB-144
    p_values = [0.002, 0.005, 0.01, 0.015, 0.02]
    bb72 = codes[0]
    bb144 = codes[3]
    decode_rows: List[Dict[str, object]] = []
    for p in p_values:
        fer_72 = simulate_decoding_error_rate(bb72, p, trials=300, seed=int(p * 10000) + 1)
        fer_144 = simulate_decoding_error_rate(bb144, p, trials=300, seed=int(p * 10000) + 2)
        raw_frame_err = round(1.0 - (1.0 - p) ** bb72.k, 4)
        decode_rows.append(
            {
                "phys_p": p,
                "unencoded_12q_err": raw_frame_err,
                "bb72_fer": fer_72,
                "bb144_fer": fer_144,
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="Total Physical Qubits (Data + Ancilla): Bivariate Bicycle vs. Surface Code",
        subtitle="Matching logical qubit count k and code distance d",
        categories=[str(r["params"]) for r in code_rows],
        series=[
            ("Bivariate Bicycle qLDPC", [float(r["bb_total_qubits"]) for r in code_rows]),
            ("Rotated Surface Code", [float(r["surface_total_qubits"]) for r in code_rows]),
        ],
        y_label="Total Physical Qubits",
        out_path=charts_dir / "bb_vs_surface_overhead.svg",
    )

    line_chart(
        title="Iterative Bit-Flip Decoding Frame Error Rate vs. Physical Error Rate",
        subtitle="Unencoded 12-qubit register vs. BB [[72,12,6]] and Gross [[144,12,12]] codes",
        x_labels=[f"{r['phys_p']:.3f}" for r in decode_rows],
        series=[
            ("Unencoded 12 Qubits", [float(r["unencoded_12q_err"]) for r in decode_rows]),
            ("BB [[72,12,6]] FER", [float(r["bb72_fer"]) for r in decode_rows]),
            ("Gross [[144,12,12]] FER", [float(r["bb144_fer"]) for r in decode_rows]),
        ],
        y_label="Frame Error Rate",
        out_path=charts_dir / "bb_logical_error_rate.svg",
    )

    return {
        "code_rows": code_rows,
        "decode_rows": decode_rows,
        "benchmark_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), indent=2))
