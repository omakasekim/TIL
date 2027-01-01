#!/usr/bin/env python3
"""Probabilistic Model Checking for Discrete-Time Markov Chains (DTMCs).

Implements:
1. DTMC representation with stochastic transition matrix P (row sums == 1) and
   state labels for PCTL (Probabilistic Computation Tree Logic) verification.
2. Exact Unbounded Reachability P(<> Target) via Gaussian elimination on
   (I - P_{?}) x = b, plus iterative Value Iteration (Jacobi) and Gauss-Seidel
   convergence comparison.
3. Bounded Reachability P(<>^{<= k} Target) and Expected Reward / Steps to
   Absorption E[<> Target] via linear system (I - P_{?}) r = c.
4. Classic Formal Verification Case Studies:
   - Knuth-Yao 6-Sided Die from Fair Coin (13 states): verifies exact 1/6 = 0.166667
     probability for every face and exact expected 11/3 = 3.6667 coin flips.
   - Bounded Retransmission Protocol (BRP) over lossy channel (loss prob p_loss in
     {0.05, 0.15, 0.25, 0.40, 0.55}, max retries K = 4): computes exact delivery
     reliability P(<> Delivered) and expected transmissions.
"""

from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart


@dataclass
class DTMC:
    n_states: int
    transitions: List[List[Tuple[int, float]]]  # transitions[s] = [(s_next, prob), ...]
    state_rewards: List[float]

    def validate(self) -> None:
        assert len(self.transitions) == self.n_states
        for s, edges in enumerate(self.transitions):
            total = sum(p for _, p in edges)
            assert abs(total - 1.0) < 1e-9, f"Row {s} sum {total} != 1.0"


def solve_linear_system(a_in: Sequence[Sequence[float]], b_in: Sequence[float]) -> List[float]:
    """Exact Gaussian elimination with partial pivoting for small dense systems."""
    n = len(b_in)
    if n == 0:
        return []
    a = [list(row) for row in a_in]
    b = list(b_in)
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(a[r][col]))
        a[col], a[piv] = a[piv], a[col]
        b[col], b[piv] = b[piv], b[col]
        diag = a[col][col]
        assert abs(diag) > 1e-12, "Singular matrix in DTMC linear system"
        for r in range(col + 1, n):
            factor = a[r][col] / diag
            if factor == 0.0:
                continue
            for c in range(col, n):
                a[r][c] -= factor * a[col][c]
            b[r] -= factor * b[col]
    x = [0.0] * n
    for r in range(n - 1, -1, -1):
        s = b[r] - sum(a[r][c] * x[c] for c in range(r + 1, n))
        x[r] = s / a[r][r]
    return x


def pctl_unbounded_reachability(dtmc: DTMC, target: Set[int], avoid: Set[int] | None = None) -> List[float]:
    """Compute exact P_s(<> target) for every state s via linear system (I - P_?) x = b."""
    avoid = avoid or set()
    # Identify states that can reach target via reverse BFS
    rev: List[List[int]] = [[] for _ in range(dtmc.n_states)]
    for u, edges in enumerate(dtmc.transitions):
        for v, p in edges:
            if p > 0:
                rev[v].append(u)
    can_reach: Set[int] = set(target)
    stack = list(target)
    while stack:
        cur = stack.pop()
        for prev in rev[cur]:
            if prev not in can_reach and prev not in avoid:
                can_reach.add(prev)
                stack.append(prev)

    prob = [0.0] * dtmc.n_states
    for t in target:
        prob[t] = 1.0
    unknown = sorted(s for s in can_reach if s not in target)
    idx_map = {s: i for i, s in enumerate(unknown)}
    m = len(unknown)
    mat = [[0.0] * m for _ in range(m)]
    rhs = [0.0] * m
    for i, s in enumerate(unknown):
        mat[i][i] = 1.0
        for v, p in dtmc.transitions[s]:
            if v in target:
                rhs[i] += p
            elif v in idx_map:
                mat[i][idx_map[v]] -= p
    sol = solve_linear_system(mat, rhs)
    for i, s in enumerate(unknown):
        prob[s] = sol[i]
    return prob


def pctl_reachability_iterative(
    dtmc: DTMC,
    target: Set[int],
    gauss_seidel: bool = False,
    tol: float = 1e-9,
    max_iters: int = 500,
) -> Tuple[List[float], int]:
    """Iterative Value Iteration (Jacobi or Gauss-Seidel) for P(<> target)."""
    x = [1.0 if s in target else 0.0 for s in range(dtmc.n_states)]
    for it in range(1, max_iters + 1):
        max_diff = 0.0
        nxt = x if gauss_seidel else list(x)
        for s in range(dtmc.n_states):
            if s in target:
                continue
            val = sum(p * (nxt[v] if gauss_seidel else x[v]) for v, p in dtmc.transitions[s])
            diff = abs(val - x[s])
            if diff > max_diff:
                max_diff = diff
            nxt[s] = val
        x = nxt
        if max_diff < tol:
            return x, it
    return x, max_iters


def pctl_bounded_reachability(dtmc: DTMC, target: Set[int], k: int) -> List[float]:
    """Compute exact step-bounded reachability P_s(<>^{<= k} target)."""
    x = [1.0 if s in target else 0.0 for s in range(dtmc.n_states)]
    for _ in range(k):
        nxt = [1.0 if s in target else sum(p * x[v] for v, p in dtmc.transitions[s]) for s in range(dtmc.n_states)]
        x = nxt
    return x


def _backward_reachable(dtmc: DTMC, goal: Set[int], blocked: Set[int]) -> Set[int]:
    """States with a path into `goal` whose earlier states all lie outside `blocked`."""
    rev: List[List[int]] = [[] for _ in range(dtmc.n_states)]
    for u, edges in enumerate(dtmc.transitions):
        for v, p in edges:
            if p > 0:
                rev[v].append(u)
    seen: Set[int] = set(goal)
    stack = list(goal)
    while stack:
        for prev in rev[stack.pop()]:
            if prev not in seen and prev not in blocked:
                seen.add(prev)
                stack.append(prev)
    return seen


def pctl_expected_reward(dtmc: DTMC, absorbing: Set[int]) -> List[float]:
    """Compute exact expected cumulative reward before reaching `absorbing`.

    As in PCTL, the value is infinite for every state that misses `absorbing` with
    positive probability; the linear system covers only the remaining states.
    """
    never = set(range(dtmc.n_states)) - _backward_reachable(dtmc, absorbing, set())
    may_miss = _backward_reachable(dtmc, never, absorbing)
    unknown = [s for s in range(dtmc.n_states) if s not in absorbing and s not in may_miss]
    idx_map = {s: i for i, s in enumerate(unknown)}
    m = len(unknown)
    mat = [[0.0] * m for _ in range(m)]
    rhs = [0.0] * m
    for i, s in enumerate(unknown):
        mat[i][i] = 1.0
        rhs[i] = dtmc.state_rewards[s]
        for v, p in dtmc.transitions[s]:
            if v in idx_map:
                mat[i][idx_map[v]] -= p
    sol = solve_linear_system(mat, rhs)
    out = [math.inf if s in may_miss else 0.0 for s in range(dtmc.n_states)]
    for i, s in enumerate(unknown):
        out[s] = sol[i]
    return out


def build_knuth_yao_die() -> DTMC:
    """Knuth-Yao 13-state DTMC simulating a fair 6-sided die using fair coin flips.
    States 0..6 are transient coin-flip nodes; states 7..12 are absorbing faces 1..6.
    """
    tr: List[List[Tuple[int, float]]] = [
        [(1, 0.5), (2, 0.5)],  # 0: start
        [(3, 0.5), (4, 0.5)],  # 1
        [(5, 0.5), (6, 0.5)],  # 2
        [(1, 0.5), (7, 0.5)],  # 3 -> loops to 1 or face 1 (state 7)
        [(8, 0.5), (9, 0.5)],  # 4 -> face 2 (8), face 3 (9)
        [(10, 0.5), (11, 0.5)],  # 5 -> face 4 (10), face 5 (11)
        [(12, 0.5), (2, 0.5)],  # 6 -> face 6 (12) or loops to 2
        [(7, 1.0)],  # 7: face 1
        [(8, 1.0)],  # 8: face 2
        [(9, 1.0)],  # 9: face 3
        [(10, 1.0)],  # 10: face 4
        [(11, 1.0)],  # 11: face 5
        [(12, 1.0)],  # 12: face 6
    ]
    rewards = [1.0] * 7 + [0.0] * 6
    d = DTMC(13, tr, rewards)
    d.validate()
    return d


def build_brp_dtmc(p_loss: float, max_retries: int = 4) -> DTMC:
    """Bounded Retransmission Protocol: states 0..max_retries are attempts;
    state (max_retries+1) = Delivered, state (max_retries+2) = Failed.
    """
    n = max_retries + 3
    delivered = max_retries + 1
    failed = max_retries + 2
    tr: List[List[Tuple[int, float]]] = [[] for _ in range(n)]
    for attempt in range(max_retries + 1):
        nxt_fail = attempt + 1 if attempt < max_retries else failed
        tr[attempt] = [(delivered, 1.0 - p_loss), (nxt_fail, p_loss)]
    tr[delivered] = [(delivered, 1.0)]
    tr[failed] = [(failed, 1.0)]
    rewards = [1.0] * (max_retries + 1) + [0.0, 0.0]
    d = DTMC(n, tr, rewards)
    d.validate()
    return d


def run_benchmarks() -> Dict[str, object]:
    die = build_knuth_yao_die()
    face_probs = [round(pctl_unbounded_reachability(die, {7 + f})[0], 6) for f in range(6)]
    expected_flips = round(pctl_expected_reward(die, set(range(7, 13)))[0], 6)
    _, iters_jacobi = pctl_reachability_iterative(die, {7}, gauss_seidel=False)
    _, iters_gs = pctl_reachability_iterative(die, {7}, gauss_seidel=True)

    # Bounded reachability curve for Knuth-Yao die termination P(<>^{\le k} Done)
    done_set = set(range(7, 13))
    bounded_rows = [
        {"k_flips": k, "prob_done_pct": round(100.0 * pctl_bounded_reachability(die, done_set, k)[0], 2)}
        for k in (1, 2, 3, 4, 5, 6, 8, 10)
    ]

    # BRP reliability across channel loss probabilities
    brp_rows: List[Dict[str, object]] = []
    for p_loss in (0.05, 0.15, 0.25, 0.40, 0.55):
        brp = build_brp_dtmc(p_loss=p_loss, max_retries=4)
        p_deliv = pctl_unbounded_reachability(brp, {5})[0]
        exp_tx = pctl_expected_reward(brp, {5, 6})[0]
        brp_rows.append(
            {
                "p_loss": p_loss,
                "delivery_prob_pct": round(100.0 * p_deliv, 3),
                "expected_tx": round(exp_tx, 3),
            }
        )

    return {
        "knuth_yao": {
            "face_probs": face_probs,
            "expected_flips": expected_flips,
            "exact_11_over_3": round(11.0 / 3.0, 6),
            "jacobi_iters": iters_jacobi,
            "gauss_seidel_iters": iters_gs,
        },
        "bounded_rows": bounded_rows,
        "brp_rows": brp_rows,
    }


def main() -> None:
    res = run_benchmarks()
    out_dir = Path(__file__).parent / "charts"

    line_chart(
        title="Knuth-Yao Die: Step-Bounded Termination Probability P(<>^{<=k} Done)",
        subtitle="Exact PCTL bounded reachability across coin-flip budgets k (E[flips] = 3.67)",
        x_labels=[f"k={r['k_flips']}" for r in res["bounded_rows"]],
        series=[("P(Terminate <= k) (%)", [r["prob_done_pct"] for r in res["bounded_rows"]])],
        y_label="Probability (%)",
        out_path=out_dir / "knuth_yao_bounded_reach.svg",
    )

    bar_chart(
        title="Bounded Retransmission Protocol (K=4 Retries): Delivery Reliability",
        subtitle="Exact PCTL P(<> Delivered) across channel packet-loss rates",
        labels=[f"loss={int(r['p_loss']*100)}%" for r in res["brp_rows"]],
        values=[r["delivery_prob_pct"] for r in res["brp_rows"]],
        y_label="Delivery Probability (%)",
        out_path=out_dir / "brp_delivery_reliability.svg",
    )

    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
