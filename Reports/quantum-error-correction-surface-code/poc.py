#!/usr/bin/env python3
"""PhD Year 2: Quantum Error Correction — Planar Surface Code & MWPM Decoder.

Implements a complete d x d Planar Surface Code bit-flip (X-error) simulator
and Minimum-Weight Perfect Matching (MWPM) syndrome decoder:
- d^2 horizontal and (d-1)^2 vertical data-qubit edges on a square lattice
- Z-stabilizer vertices measure parity of adjacent data qubits, producing
  syndrome defects whenever an odd number of incident qubits suffer X-errors
- Exact Minimum-Weight Perfect Matching (MWPM) decoder pairing defects either
  to each other or to the left/right rough X-boundaries (DP over defect subsets
  for <= 12 defects, DP over lattice columns above that; both are exact)
- Logical X_L error check: counts parity of residual errors (E xor C) crossing
  any vertical cut (logical Z_L operator)
- Monte Carlo threshold sweep across physical error rates p in [0.02 .. 0.14]
  for distances d in {3, 5, 7}, showing error suppression below the surface-code
  threshold
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart

Coord = Tuple[int, int]  # (row, col)


class PlanarSurfaceCode:
    """d x d Planar Surface Code for X (bit-flip) error correction.

    Geometry of the standard (unrotated) planar code:
    - Horizontal data qubits H[r][c] for r in 0..d-1, c in 0..d-1 (d^2 qubits)
    - Vertical data qubits V[r][c] for r in 0..d-2, c in 0..d-2 ((d-1)^2 qubits)
    - Z-stabilizers (vertices) at (r, c) for r in 0..d-1, c in 0..d-2. Each touches:
      - Left horizontal edge H[r][c]
      - Right horizontal edge H[r][c+1]
      - Up vertical edge V[r-1][c] (if r > 0)
      - Down vertical edge V[r][c] (if r < d-1)
    - Left rough boundary at c = -1 (reached via H[r][0], distance c + 1)
    - Right rough boundary at c = d-1 (reached via H[r][d-1], distance (d - 1) - c)
    - Logical Z_L = all H[r][0] for r in 0..d-1 (the leftmost column of edges). A closed
      loop crosses it an even number of times, a left-to-right chain an odd number
      of times (logical X_L error).
    """

    def __init__(self, d: int) -> None:
        if d < 3 or d % 2 == 0:
            raise ValueError("Code distance d must be an odd integer >= 3")
        self.d = d
        self.num_data_qubits = d * d + (d - 1) * (d - 1)
        self.num_z_stabs = d * (d - 1)

    def sample_errors(self, p: float, rng: random.Random) -> Tuple[List[List[int]], List[List[int]]]:
        d = self.d
        h_err = [[1 if rng.random() < p else 0 for _ in range(d)] for _ in range(d)]
        v_err = [[1 if rng.random() < p else 0 for _ in range(d - 1)] for _ in range(d - 1)]
        return h_err, v_err

    def measure_syndrome(self, h_err: List[List[int]], v_err: List[List[int]]) -> List[Coord]:
        """Return list of triggered Z-stabilizer defect coordinates (r, c)."""
        d = self.d
        defects: List[Coord] = []
        for r in range(d):
            for c in range(d - 1):
                parity = h_err[r][c] ^ h_err[r][c + 1]
                if r > 0:
                    parity ^= v_err[r - 1][c]
                if r < d - 1:
                    parity ^= v_err[r][c]
                if parity:
                    defects.append((r, c))
        return defects

    def boundary_dist(self, pt: Coord) -> Tuple[int, str]:
        """Distance to nearest rough X-boundary ('L' at c=-1 or 'R' at c=d-1)."""
        _, c = pt
        dist_left = c + 1
        dist_right = (self.d - 1) - c
        if dist_left <= dist_right:
            return dist_left, "L"
        return dist_right, "R"

    def mwpm_decode_left_crossings(self, defects: Sequence[Coord]) -> int:
        """Compute minimum-weight perfect matching of defects (to each other or boundaries)
        and return the parity of correction edges crossing the left boundary (col 0 = Z_L).

        Only the boundary pairs matter for that parity:
        - Pairing two interior defects (r1, c1) and (r2, c2) via shortest Manhattan path
          stays strictly inside columns [0..d-2], so it crosses col 0 ZERO times!
        - Pairing a defect to the RIGHT boundary crosses col 0 ZERO times!
        - Pairing a defect to the LEFT boundary crosses col 0 ONCE (flips Z_L parity)!
        """
        m = len(defects)
        if m == 0:
            return 0

        b_info = [self.boundary_dist(pt) for pt in defects]

        # Exact DP over defect subsets; its cost doubles per defect, so only for small m
        if m <= 12:
            full = (1 << m) - 1
            dp: List[int] = [10**9] * (1 << m)
            left_par: List[int] = [0] * (1 << m)
            dp[0] = 0

            for mask in range(1, 1 << m):
                # Pick lowest set bit i
                lsb = mask & -mask
                i = lsb.bit_length() - 1
                rest = mask ^ lsb

                # Option 1: match i to its nearest boundary
                b_cost, b_side = b_info[i]
                cand_cost = dp[rest] + b_cost
                if cand_cost < dp[mask]:
                    dp[mask] = cand_cost
                    left_par[mask] = left_par[rest] ^ (1 if b_side == "L" else 0)

                # Option 2: match i to another defect j in rest
                r_i, c_i = defects[i]
                sub = rest
                while sub:
                    j_bit = sub & -sub
                    j = j_bit.bit_length() - 1
                    sub ^= j_bit
                    r_j, c_j = defects[j]
                    dist_ij = abs(r_i - r_j) + abs(c_i - c_j)
                    rem2 = rest ^ j_bit
                    cand2 = dp[rem2] + dist_ij
                    if cand2 < dp[mask]:
                        dp[mask] = cand2
                        left_par[mask] = left_par[rem2]

            return left_par[full]

        return self._lattice_decode_left_crossings(defects)

    def _lattice_decode_left_crossings(self, defects: Sequence[Coord]) -> int:
        """Left-boundary parity of a minimum-weight correction, by exact DP over columns.

        A minimum-weight matching has the same weight as the lightest set of data qubits
        that reproduces the syndrome, so cost[h] holds the lightest way to explain every
        column to the right of horizontal edge column h (a d-bit mask). The work is fixed
        at O(d^2 * 2^d), whatever the number of defects.
        """
        d = self.d
        size = 1 << d
        syndrome = [0] * (d - 1)
        for r, c in defects:
            syndrome[c] |= 1 << r
        weight = [h.bit_count() for h in range(size)]
        cost = weight
        for c in range(d - 2, -1, -1):
            cost = [cost[h ^ syndrome[c]] for h in range(size)]
            for r in range(d - 1):
                flip = 3 << r  # vertical edge V[r][c] flips vertices (r, c) and (r+1, c)
                cost = [min(w, cost[h ^ flip] + 1) for h, w in enumerate(cost)]
            cost = [w + weight[h] for h, w in enumerate(cost)]
        best_even = min(w for h, w in enumerate(cost) if weight[h] % 2 == 0)
        best_odd = min(w for h, w in enumerate(cost) if weight[h] % 2 == 1)
        return 1 if best_odd < best_even else 0

    def run_trial(self, p: float, rng: random.Random) -> bool:
        """Run one QEC cycle. Returns True if a logical X_L error occurred after decoding."""
        h_err, v_err = self.sample_errors(p, rng)
        defects = self.measure_syndrome(h_err, v_err)
        corr_left_parity = self.mwpm_decode_left_crossings(defects)
        # Actual error crossings of logical Z_L (leftmost column H[r][0])
        err_left_parity = 0
        for r in range(self.d):
            err_left_parity ^= h_err[r][0]
        return (err_left_parity ^ corr_left_parity) == 1


def run_benchmarks() -> Dict[str, object]:
    distances = [3, 5, 7]
    phys_rates = [0.02, 0.04, 0.06, 0.08, 0.10, 0.14]
    trials = 600
    results: Dict[int, List[float]] = {}
    table_rows: List[Dict[str, object]] = []

    for d in distances:
        code = PlanarSurfaceCode(d)
        rates_d: List[float] = []
        for p in phys_rates:
            rng = random.Random(2026 + d * 1000 + int(p * 1000))
            logical_errs = sum(1 for _ in range(trials) if code.run_trial(p, rng))
            p_l = round(logical_errs / trials, 4)
            rates_d.append(p_l)
            table_rows.append(
                {
                    "distance": d,
                    "data_qubits": code.num_data_qubits,
                    "p_phys": p,
                    "p_logical": p_l,
                    "trials": trials,
                }
            )
        results[d] = rates_d

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="Planar Surface Code Logical Error Rate vs Physical Error Rate (MWPM)",
        subtitle="Below threshold (~10%), increasing distance d=3->5->7 suppresses logical errors",
        x_labels=[f"p={p:.2f}" for p in phys_rates],
        series=[
            (f"d={d} ({d * d + (d - 1) ** 2} qubits)", results[d])
            for d in distances
        ],
        y_label="Logical Error Rate p_L",
        out_path=charts_dir / "surface_code_threshold.svg",
    )

    # Highlight sub-threshold error suppression at p = 0.04 and p = 0.06
    idx_04 = phys_rates.index(0.04)
    idx_06 = phys_rates.index(0.06)
    grouped_bar_chart(
        title="Sub-Threshold Logical Error Suppression by Code Distance",
        subtitle="p_L falls as distance scales from d=3 to d=7 (600 Monte Carlo shots)",
        categories=[f"d={d}" for d in distances],
        series=[
            ("p_phys = 0.04", [results[d][idx_04] for d in distances]),
            ("p_phys = 0.06", [results[d][idx_06] for d in distances]),
        ],
        y_label="Logical Error Rate p_L",
        out_path=charts_dir / "surface_code_suppression.svg",
    )

    return {"trials_per_point": trials, "phys_rates": phys_rates, "by_distance": results}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
