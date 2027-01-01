#!/usr/bin/env python3
"""LatticeFold: Post-Quantum Lattice-Based Folding & IVC Simulator.

Implements:
1. Cyclotomic ring R_q = Z_q[X]/(X^d + 1) arithmetic with centered reduction
   and l_inf norm tracking for Module-SIS security.
2. Ajtai-style linear ring commitment C = A * w mod q over R_q.
3. Gadget base-b decomposition G^{-1}(w) that splits a folded witness back into
   low-norm chunks (||w_i||_inf <= b/2) before folding, which keeps the norm
   bounded across IVC steps.
4. Comparison of Naive Folding (norm grows without bound: the worst case linearly
   in the number of steps) vs LatticeFold Decomposed Folding (fixed worst case at
   any depth) with Fiat-Shamir challenge sampling and binding checks.

The sumcheck that proves the limbs small in the full protocol is not modelled.
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart

RING_D = 16
CHALLENGE_WEIGHT = 4  # l_1 norm of a folding challenge
MOD_Q = 65537  # Prime q = 2^16 + 1


def center_mod(x: int, q: int = MOD_Q) -> int:
    """Map integer into centered interval [-(q-1)//2, (q-1)//2]."""
    v = x % q
    return v - q if v > q // 2 else v


def poly_add(a: Sequence[int], b: Sequence[int], q: int = MOD_Q) -> List[int]:
    return [center_mod(x + y, q) for x, y in zip(a, b)]


def poly_sub(a: Sequence[int], b: Sequence[int], q: int = MOD_Q) -> List[int]:
    return [center_mod(x - y, q) for x, y in zip(a, b)]


def poly_mul(a: Sequence[int], b: Sequence[int], q: int = MOD_Q) -> List[int]:
    """Negacyclic multiplication in Z_q[X]/(X^d + 1)."""
    d = len(a)
    res = [0] * d
    for i, ai in enumerate(a):
        if ai == 0:
            continue
        for j, bj in enumerate(b):
            if bj == 0:
                continue
            idx = i + j
            if idx < d:
                res[idx] += ai * bj
            else:
                res[idx - d] -= ai * bj
    return [center_mod(v, q) for v in res]


def vec_inf_norm(vec: Sequence[Sequence[int]]) -> int:
    return max((abs(c) for poly in vec for c in poly), default=0)


def sample_ajtai_matrix(rows: int, cols: int, d: int = RING_D, seed: int = 101) -> List[List[List[int]]]:
    rng = random.Random(seed)
    return [
        [[center_mod(rng.randrange(MOD_Q)) for _ in range(d)] for _ in range(cols)]
        for _ in range(rows)
    ]


def ajtai_commit(mat_a: Sequence[Sequence[Sequence[int]]], witness: Sequence[Sequence[int]]) -> List[List[int]]:
    """Compute Ajtai commitment C = A * w in R_q^rows."""
    d = len(witness[0])
    out: List[List[int]] = []
    for row in mat_a:
        acc = [0] * d
        for a_ij, w_j in zip(row, witness):
            prod = poly_mul(a_ij, w_j)
            acc = poly_add(acc, prod)
        out.append(acc)
    return out


def sample_small_challenge(transcript: str, d: int = RING_D, weight: int = CHALLENGE_WEIGHT) -> List[int]:
    """Sample a sparse ternary challenge polynomial c in {-1, 0, 1}^d with ||c||_1 = weight."""
    digest = hashlib.sha256(transcript.encode()).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))
    poly = [0] * d
    indices = rng.sample(range(d), weight)
    for idx in indices:
        poly[idx] = rng.choice((-1, 1))
    return poly


def gadget_decompose_vec(
    witness: Sequence[Sequence[int]],
    base: int = 4,
    num_limbs: int = 3,
) -> List[List[List[int]]]:
    """Balanced base-b decomposition: w = sum_{k=0}^{L-1} b^k * w^(k) with ||w^(k)||_inf <= b//2.

    A remainder of exactly b/2 takes the sign of the value, so that c and -c always have the
    same number of limbs and every |c| <= (b/2) * (b^L - 1) / (b - 1) fits.
    """
    limbs: List[List[List[int]]] = [[[0] * len(witness[0]) for _ in witness] for _ in range(num_limbs)]
    half = base // 2
    for j, poly in enumerate(witness):
        for i, coeff in enumerate(poly):
            val = coeff
            for k in range(num_limbs):
                rem = val % base
                if rem > half or (2 * rem == base and val < 0):
                    rem -= base
                limbs[k][j][i] = rem
                val = (val - rem) // base
            if val != 0:
                raise ValueError(f"Coefficient {coeff} exceeds decomposition capacity for base={base}, L={num_limbs}")
    return limbs


def gadget_recompose_vec(limbs: Sequence[Sequence[Sequence[int]]], base: int = 4) -> List[List[int]]:
    cols = len(limbs[0])
    d = len(limbs[0][0])
    out = [[0] * d for _ in range(cols)]
    factor = 1
    for limb in limbs:
        for j in range(cols):
            for i in range(d):
                out[j][i] = center_mod(out[j][i] + factor * limb[j][i])
        factor *= base
    return out


@dataclass
class LatticeInstance:
    commitment: List[List[int]]
    norm_bound: int


def verify_opening(
    mat_a: Sequence[Sequence[Sequence[int]]],
    inst: LatticeInstance,
    witness: Sequence[Sequence[int]],
) -> bool:
    """Verify both Ajtai commitment equality and Module-SIS norm bound."""
    if vec_inf_norm(witness) > inst.norm_bound:
        return False
    return ajtai_commit(mat_a, witness) == inst.commitment


def _commit_tag(*commitments: Sequence[Sequence[int]]) -> str:
    """Hash complete commitments, so that no coefficient can change after the challenge."""
    return hashlib.sha256(repr([[list(p) for p in c] for c in commitments]).encode()).hexdigest()


def latticefold_norm_bound(base: int, num_limbs: int, fresh_norm: int = 1) -> int:
    """Worst-case norm after any number of steps: each limb adds ||c||_1 * b/2."""
    return fresh_norm + num_limbs * CHALLENGE_WEIGHT * (base // 2)


def naive_fold(
    inst1: LatticeInstance,
    w1: Sequence[Sequence[int]],
    inst2: LatticeInstance,
    w2: Sequence[Sequence[int]],
    step: int,
) -> Tuple[LatticeInstance, List[List[int]]]:
    """Fold w_new = w1 + c * w2 directly without gadget decomposition (norm grows each step)."""
    c = sample_small_challenge(f"naive:{step}:{_commit_tag(inst1.commitment, inst2.commitment)}")
    w_fold = [poly_add(p1, poly_mul(c, p2)) for p1, p2 in zip(w1, w2)]
    c_fold = [poly_add(c1, poly_mul(c, c2)) for c1, c2 in zip(inst1.commitment, inst2.commitment)]
    # Worst-case norm bound grows by ||c||_1 * ||w2|| per step
    bound = inst1.norm_bound + CHALLENGE_WEIGHT * inst2.norm_bound
    return LatticeInstance(c_fold, bound), w_fold


def latticefold_step(
    mat_a: Sequence[Sequence[Sequence[int]]],
    running_inst: LatticeInstance,
    running_w: Sequence[Sequence[int]],
    fresh_inst: LatticeInstance,
    fresh_w: Sequence[Sequence[int]],
    step: int,
    base: int = 4,
    num_limbs: int = 3,
    sis_limit: int = 64,
) -> Tuple[LatticeInstance, List[List[int]], Dict[str, int]]:
    """LatticeFold decomposed folding: decompose running witness into low-norm limbs,
    commit limbs, verify recombination, then fold all limbs + fresh witness with small challenges.
    """
    limbs = gadget_decompose_vec(running_w, base=base, num_limbs=num_limbs)
    limb_commits = [ajtai_commit(mat_a, limb) for limb in limbs]

    # Verifier checks exact gadget recombination on commitments: sum b^k * C^(k) == running_inst.commitment
    d = len(running_w[0])
    recomb_c = [[0] * d for _ in range(len(mat_a))]
    factor = 1
    for lc in limb_commits:
        for r in range(len(mat_a)):
            for i in range(d):
                recomb_c[r][i] = center_mod(recomb_c[r][i] + factor * lc[r][i])
        factor *= base
    if recomb_c != running_inst.commitment:
        raise ValueError("LatticeFold gadget commitment recombination failed")

    # Fold fresh witness and all decomposed limbs using independent sparse ternary challenges
    folded_w = [list(p) for p in fresh_w]
    folded_c = [list(p) for p in fresh_inst.commitment]
    tag = _commit_tag(running_inst.commitment, fresh_inst.commitment, *limb_commits)
    for k, (limb, lc) in enumerate(zip(limbs, limb_commits)):
        ch = sample_small_challenge(f"lfold:{step}:{k}:{tag}")
        folded_w = [poly_add(fw, poly_mul(ch, lw)) for fw, lw in zip(folded_w, limb)]
        folded_c = [poly_add(fc, poly_mul(ch, lci)) for fc, lci in zip(folded_c, lc)]

    actual_norm = vec_inf_norm(folded_w)
    if actual_norm > sis_limit:
        raise ValueError(f"Folded witness exceeded Module-SIS bound: {actual_norm} > {sis_limit}")

    return (
        LatticeInstance(folded_c, sis_limit),
        folded_w,
        {"limbs": num_limbs, "folded_norm": actual_norm},
    )


LONG_RUN = 400
CHART_STEPS = (1, 10, 50, 100, 200, 300, 400)


def run_benchmarks() -> Dict[str, object]:
    """Compare norm growth across IVC steps: Naive Folding vs LatticeFold."""
    rng = random.Random(2026)
    rows, cols = 2, 4
    mat_a = sample_ajtai_matrix(rows, cols, RING_D, seed=101)
    sis_limit = 64

    def fresh_pair(tag: int) -> Tuple[LatticeInstance, List[List[int]]]:
        w = [[rng.choice((-1, 0, 1)) for _ in range(RING_D)] for _ in range(cols)]
        return LatticeInstance(ajtai_commit(mat_a, w), 1), w

    n_inst, n_w = fresh_pair(0)
    lf_inst, lf_w = LatticeInstance(n_inst.commitment, sis_limit), [list(p) for p in n_w]

    steps = []
    naive_norms = []
    naive_bounds = []
    lf_norms = []
    lf_times_ms = []

    for s in range(1, LONG_RUN + 1):
        f_inst, f_w = fresh_pair(s)
        n_inst, n_w = naive_fold(n_inst, n_w, f_inst, f_w, step=s)
        n_norm = vec_inf_norm(n_w)

        t0 = time.perf_counter()
        lf_inst, lf_w, info = latticefold_step(mat_a, lf_inst, lf_w, f_inst, f_w, step=s, sis_limit=sis_limit)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        assert verify_opening(mat_a, lf_inst, lf_w)

        steps.append(f"Step {s}")
        naive_norms.append(n_norm)
        naive_bounds.append(n_inst.norm_bound)
        lf_norms.append(info["folded_norm"])
        lf_times_ms.append(round(dt_ms, 3))

    first_broken_bound = next(i for i, v in enumerate(naive_bounds, 1) if v > sis_limit)
    first_broken_norm = next(i for i, v in enumerate(naive_norms, 1) if v > sis_limit)

    # Measure decomposition base tradeoffs (base 2, 4, 8)
    base_rows = []
    for base, limbs in [(2, 5), (4, 3), (8, 2)]:
        test_inst, test_w = fresh_pair(99)
        t0 = time.perf_counter()
        cur_i, cur_w = LatticeInstance(test_inst.commitment, 128), test_w
        max_n = 0
        for s in range(5):
            fi, fw = fresh_pair(200 + s)
            cur_i, cur_w, inf = latticefold_step(mat_a, cur_i, cur_w, fi, fw, step=s, base=base, num_limbs=limbs, sis_limit=128)
            max_n = max(max_n, inf["folded_norm"])
        dt = (time.perf_counter() - t0) * 1000.0
        base_rows.append(
            {
                "base": base,
                "limbs": limbs,
                "max_norm": max_n,
                "worst_case_norm": latticefold_norm_bound(base, limbs),
                "five_step_ms": round(dt, 3),
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="LatticeFold vs Naive Folding: Witness l_inf Norm Across IVC Steps",
        subtitle="Measured norms; the Module-SIS limit in this model is 64",
        x_labels=[str(s) for s in CHART_STEPS],
        series=[
            ("Naive Folding (Unbounded)", [naive_norms[s - 1] for s in CHART_STEPS]),
            ("LatticeFold (Decomposed)", [lf_norms[s - 1] for s in CHART_STEPS]),
        ],
        y_label="Witness l_inf Norm",
        out_path=charts_dir / "norm_growth_comparison.svg",
    )
    bar_chart(
        title="LatticeFold Decomposition Base vs Peak Witness Norm",
        subtitle="Smaller base increases limb count but tightens folded l_inf norm",
        labels=[f"b={r['base']} (L={r['limbs']})" for r in base_rows],
        values=[r["max_norm"] for r in base_rows],
        y_label="Peak Folded l_inf Norm",
        out_path=charts_dir / "gadget_base_tradeoff.svg",
    )

    return {
        "steps": steps[:10],
        "naive_norms": naive_norms[:10],
        "naive_norm_bounds": naive_bounds[:10],
        "latticefold_norms": lf_norms[:10],
        "long_run_steps": LONG_RUN,
        "chart_steps": {s: [naive_norms[s - 1], lf_norms[s - 1]] for s in CHART_STEPS},
        "naive_bound_first_over_limit": first_broken_bound,
        "naive_norm_first_over_limit": first_broken_norm,
        "latticefold_peak_norm": max(lf_norms),
        "avg_step_ms": round(sum(lf_times_ms) / len(lf_times_ms), 3),
        "sis_limit": sis_limit,
        "base_tradeoff": base_rows,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
