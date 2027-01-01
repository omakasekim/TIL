#!/usr/bin/env python3
"""Static Analysis: Interval Domain vs. Octagon Domain (DBM) Abstract Interpretation.

Implements:
1. Non-relational Interval Domain ([l, u] per variable) with widening.
2. Relational Octagon Domain (Miné 2006) using Difference Bound Matrices (DBM)
   of size 2n x 2n encoding constraints +/- x_i +/- x_j <= c, with exact
   Floyd-Warshall shortest-path closure + tightening in O(n^3).
3. Abstract interpreter verifying 5 classic relational safety invariants (e.g.
   array bounds i < N via i == j, loop conservation i + j == N, difference bounds)
   comparing Interval precision vs. Octagon precision and O(n) vs. O(n^3) closure cost.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart

INF = 10**9


# ---------------------------------------------------------------------------
# 1. Non-Relational Interval Domain
# ---------------------------------------------------------------------------

class IntervalState:
    def __init__(self, n: int, bounds: List[Tuple[int, int]] | None = None) -> None:
        self.n = n
        self.bounds: List[Tuple[int, int]] = list(bounds) if bounds else [(-INF, INF) for _ in range(n)]

    def copy(self) -> IntervalState:
        return IntervalState(self.n, self.bounds)

    def assign_const(self, v: int, c: int) -> None:
        self.bounds[v] = (c, c)

    def assign_add_const(self, dst: int, src: int, delta: int) -> None:
        lo, hi = self.bounds[src]
        nlo = -INF if lo <= -INF // 2 else lo + delta
        nhi = INF if hi >= INF // 2 else hi + delta
        self.bounds[dst] = (nlo, nhi)

    def assume_le_const(self, v: int, c: int) -> None:
        lo, hi = self.bounds[v]
        self.bounds[v] = (lo, min(hi, c))

    def assume_ge_const(self, v: int, c: int) -> None:
        lo, hi = self.bounds[v]
        self.bounds[v] = (max(lo, c), hi)

    def join(self, other: IntervalState) -> IntervalState:
        return IntervalState(
            self.n,
            [(min(a[0], b[0]), max(a[1], b[1])) for a, b in zip(self.bounds, other.bounds)],
        )

    def widen(self, other: IntervalState) -> IntervalState:
        out: List[Tuple[int, int]] = []
        for (l1, u1), (l2, u2) in zip(self.bounds, other.bounds):
            lo = -INF if l2 < l1 else l1
            hi = INF if u2 > u1 else u1
            out.append((lo, hi))
        return IntervalState(self.n, out)

    def can_prove_diff_le(self, x: int, y: int, c: int) -> bool:
        """Check if x - y <= c follows from intervals (max(x) - min(y) <= c)."""
        _, ux = self.bounds[x]
        ly, _ = self.bounds[y]
        if ux >= INF // 2 or ly <= -INF // 2:
            return False
        return (ux - ly) <= c

    def can_prove_sum_le(self, x: int, y: int, c: int) -> bool:
        _, ux = self.bounds[x]
        _, uy = self.bounds[y]
        if ux >= INF // 2 or uy >= INF // 2:
            return False
        return (ux + uy) <= c

    def can_prove_var_le(self, x: int, c: int) -> bool:
        return self.bounds[x][1] <= c


# ---------------------------------------------------------------------------
# 2. Relational Octagon Domain (2n x 2n Difference Bound Matrix)
# ---------------------------------------------------------------------------
# Index mapping for variable i in 0..n-1:
#   pos(i) = 2*i     represents +x_i
#   neg(i) = 2*i + 1 represents -x_i
# DBM entry M[a][b] = c encodes:  v_b - v_a <= c
# Examples:
#   x_i - x_j <= c  <=>  pos(i) - pos(j) <= c  => M[pos(j)][pos(i)] <= c AND M[neg(i)][neg(j)] <= c
#   x_i + x_j <= c  <=>  pos(i) - neg(j) <= c  => M[neg(j)][pos(i)] <= c AND M[neg(i)][pos(j)] <= c
#   x_i <= c        <=>  2*x_i <= 2c           => M[neg(i)][pos(i)] <= 2c
#   -x_i <= c       <=>  -2*x_i <= 2c          => M[pos(i)][neg(i)] <= 2c

class OctagonState:
    def __init__(self, n: int, mat: List[List[int]] | None = None) -> None:
        self.n = n
        dim = 2 * n
        if mat is not None:
            self.m = [list(row) for row in mat]
        else:
            self.m = [[0 if i == j else INF for j in range(dim)] for i in range(dim)]
        self.closure_ops = 0

    def copy(self) -> OctagonState:
        st = OctagonState(self.n, self.m)
        st.closure_ops = self.closure_ops
        return st

    def _bar(self, idx: int) -> int:
        return idx ^ 1

    def add_constraint(self, a: int, b: int, c: int) -> None:
        """Enforce v_b - v_a <= c and its coherent dual v_{bar(a)} - v_{bar(b)} <= c."""
        if c < self.m[a][b]:
            self.m[a][b] = c
        ba, bb = self._bar(a), self._bar(b)
        if c < self.m[bb][ba]:
            self.m[bb][ba] = c

    def close(self) -> int:
        """Floyd-Warshall shortest-path closure + octagon strengthening. Returns ops count."""
        dim = 2 * self.n
        m = self.m
        ops = 0
        for k in range(dim):
            mk = m[k]
            for i in range(dim):
                mik = m[i][k]
                if mik >= INF // 2:
                    continue
                mi = m[i]
                for j in range(dim):
                    ops += 1
                    cand = mik + mk[j]
                    if cand < mi[j]:
                        mi[j] = cand
        # Tightening: M[i][j] = min(M[i][j], floor(M[i][bar(i)]/2) + floor(M[bar(j)][j]/2))
        for i in range(dim):
            hi = m[i][i ^ 1]
            if hi >= INF // 2:
                continue
            for j in range(dim):
                hj = m[j ^ 1][j]
                if hj >= INF // 2:
                    continue
                cand = (hi // 2) + (hj // 2)
                if cand < m[i][j]:
                    m[i][j] = cand
        self.closure_ops += ops
        return ops

    def assign_const(self, v: int, c: int) -> None:
        self.forget(v)
        self.add_constraint(2 * v + 1, 2 * v, 2 * c)      # x_v <= c
        self.add_constraint(2 * v, 2 * v + 1, -2 * c)     # -x_v <= -c
        self.close()

    def forget(self, v: int) -> None:
        self.close()
        dim = 2 * self.n
        for idx in (2 * v, 2 * v + 1):
            for k in range(dim):
                if k != idx:
                    self.m[idx][k] = INF
                    self.m[k][idx] = INF

    def assign_shift(self, v: int, delta: int) -> None:
        """Exact invertible transfer function for v := v + delta."""
        dim = 2 * self.n
        p, q = 2 * v, 2 * v + 1
        for k in range(dim):
            if k not in (p, q):
                if self.m[k][p] < INF // 2:
                    self.m[k][p] += delta
                if self.m[p][k] < INF // 2:
                    self.m[p][k] -= delta
                if self.m[k][q] < INF // 2:
                    self.m[k][q] -= delta
                if self.m[q][k] < INF // 2:
                    self.m[q][k] += delta
        if self.m[q][p] < INF // 2:
            self.m[q][p] += 2 * delta
        if self.m[p][q] < INF // 2:
            self.m[p][q] -= 2 * delta

    def assume_le_const(self, v: int, c: int) -> None:
        self.add_constraint(2 * v + 1, 2 * v, 2 * c)
        self.close()

    def assume_ge_const(self, v: int, c: int) -> None:
        self.add_constraint(2 * v, 2 * v + 1, -2 * c)
        self.close()

    def assume_diff_le(self, x: int, y: int, c: int) -> None:
        """Enforce x - y <= c."""
        self.add_constraint(2 * y, 2 * x, c)
        self.close()

    def join(self, other: OctagonState) -> OctagonState:
        self.close()
        other.close()
        dim = 2 * self.n
        res = [[max(self.m[i][j], other.m[i][j]) for j in range(dim)] for i in range(dim)]
        return OctagonState(self.n, res)

    def widen(self, other: OctagonState) -> OctagonState:
        dim = 2 * self.n
        res = [
            [self.m[i][j] if other.m[i][j] <= self.m[i][j] else INF for j in range(dim)]
            for i in range(dim)
        ]
        return OctagonState(self.n, res)

    def equals(self, other: OctagonState) -> bool:
        return self.m == other.m

    def can_prove_diff_le(self, x: int, y: int, c: int) -> bool:
        self.close()
        return self.m[2 * y][2 * x] <= c

    def can_prove_sum_le(self, x: int, y: int, c: int) -> bool:
        self.close()
        return self.m[2 * y + 1][2 * x] <= c

    def can_prove_var_le(self, x: int, c: int) -> bool:
        self.close()
        return self.m[2 * x + 1][2 * x] <= 2 * c


def run_relational_verification_suite() -> Dict[str, Dict[str, bool]]:
    """Run 5 relational safety verification benchmarks in both Interval and Octagon domains."""
    results: Dict[str, Dict[str, bool]] = {}

    # Benchmark 1: Lockstep loop (i=0; j=0; while (i < 10) { i++; j++; } -> prove j <= 10 and i - j <= 0)
    iv_init = IntervalState(2)
    iv_init.assign_const(0, 0)
    iv_init.assign_const(1, 0)
    iv = iv_init.copy()
    for _ in range(15):
        body = iv.copy()
        body.assume_le_const(0, 9)
        body.assign_add_const(0, 0, 1)
        body.assign_add_const(1, 1, 1)
        nxt = iv.widen(iv.join(body))
        if nxt.bounds == iv.bounds:
            break
        iv = nxt
    # Narrowing step recovers loop-guard upper bound on i, but Interval cannot transfer it to j
    body_n = iv.copy()
    body_n.assume_le_const(0, 9)
    body_n.assign_add_const(0, 0, 1)
    body_n.assign_add_const(1, 1, 1)
    iv = iv_init.join(body_n)
    iv_exit = iv.copy()
    iv_exit.assume_ge_const(0, 10)

    oc_init = OctagonState(2)
    oc_init.assign_const(0, 0)
    oc_init.assign_const(1, 0)
    oc = oc_init.copy()
    for _ in range(15):
        body_o = oc.copy()
        body_o.assume_le_const(0, 9)
        body_o.assign_shift(0, 1)
        body_o.assign_shift(1, 1)
        nxt_o = oc.widen(oc.join(body_o))
        if nxt_o.equals(oc):
            break
        oc = nxt_o
    # Narrowing step + Octagon closure transfers i <= 10 through i == j to prove j <= 10
    body_on = oc.copy()
    body_on.assume_le_const(0, 9)
    body_on.assign_shift(0, 1)
    body_on.assign_shift(1, 1)
    oc = oc_init.join(body_on)
    oc_exit = oc.copy()
    oc_exit.assume_ge_const(0, 10)
    results["lockstep_diff_i_eq_j"] = {
        "interval_proved": iv_exit.can_prove_diff_le(0, 1, 0) and iv_exit.can_prove_diff_le(1, 0, 0),
        "octagon_proved": oc_exit.can_prove_diff_le(0, 1, 0) and oc_exit.can_prove_diff_le(1, 0, 0),
    }
    results["lockstep_array_bound_j_le_10"] = {
        "interval_proved": iv_exit.can_prove_var_le(1, 10),
        "octagon_proved": oc_exit.can_prove_var_le(1, 10),
    }

    # Benchmark 3: Conservation loop (i=0; j=20; while (i < 20) { i++; j--; } -> prove i + j <= 20)
    iv2_init = IntervalState(2)
    iv2_init.assign_const(0, 0)
    iv2_init.assign_const(1, 20)
    iv2 = iv2_init.copy()
    for _ in range(15):
        b2 = iv2.copy()
        b2.assume_le_const(0, 19)
        b2.assign_add_const(0, 0, 1)
        b2.assign_add_const(1, 1, -1)
        nxt2 = iv2.widen(iv2.join(b2))
        if nxt2.bounds == iv2.bounds:
            break
        iv2 = nxt2
    # One narrowing step brings back the upper bound i <= 20 that widening dropped
    b2n = iv2.copy()
    b2n.assume_le_const(0, 19)
    b2n.assign_add_const(0, 0, 1)
    b2n.assign_add_const(1, 1, -1)
    iv2 = iv2_init.join(b2n)

    oc2_init = OctagonState(2)
    oc2_init.assign_const(0, 0)
    oc2_init.assign_const(1, 20)
    oc2 = oc2_init.copy()
    for _ in range(15):
        bo2 = oc2.copy()
        bo2.assume_le_const(0, 19)
        bo2.assign_shift(0, 1)
        bo2.assign_shift(1, -1)
        nxto2 = oc2.widen(oc2.join(bo2))
        if nxto2.equals(oc2):
            break
        oc2 = nxto2
    bo2n = oc2.copy()
    bo2n.assume_le_const(0, 19)
    bo2n.assign_shift(0, 1)
    bo2n.assign_shift(1, -1)
    oc2 = oc2_init.join(bo2n)

    results["conservation_i_plus_j_le_20"] = {
        "interval_proved": iv2.can_prove_sum_le(0, 1, 20),
        "octagon_proved": oc2.can_prove_sum_le(0, 1, 20),
    }

    # Benchmark 4: Non-negative bound on j. Nothing is assumed here: i <= 20 comes from the
    # narrowing step and i + j == 20 from the closure, which together give j >= 0.
    oc2.close()
    results["conservation_j_ge_0"] = {
        "interval_proved": iv2.bounds[1][0] >= 0,
        "octagon_proved": oc2.m[2 * 1][2 * 1 + 1] <= 0,
    }

    # Benchmark 5: Simple unary bound (i = 0; while (i < 10) i++; -> i <= 10)
    results["unary_loop_bound_i_le_10"] = {
        "interval_proved": iv_exit.can_prove_var_le(0, 10),
        "octagon_proved": oc_exit.can_prove_var_le(0, 10),
    }
    return results


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    suite = run_relational_verification_suite()
    iv_proved = sum(1 for v in suite.values() if v["interval_proved"])
    oc_proved = sum(1 for v in suite.values() if v["octagon_proved"])

    # Scaling of DBM Floyd-Warshall closure O((2n)^3) vs. Interval join O(n)
    ns = [2, 4, 6, 8, 10]
    iv_ops: List[float] = []
    oc_ops: List[float] = []
    cost_bench: Dict[str, Dict[str, int]] = {}
    for n in ns:
        st = OctagonState(n)
        # Bound every pair, as in a closed relational state: no row is skipped as unconstrained
        for a in range(2 * n):
            for b in range(2 * n):
                if a != b:
                    st.add_constraint(a, b, 10)
        ops = st.close()
        iv_op = 2 * n
        iv_ops.append(float(iv_op))
        oc_ops.append(float(ops))
        cost_bench[f"n={n}"] = {"interval_ops": iv_op, "octagon_closure_ops": ops}

    bar_chart(
        title="Relational Safety Properties Proved (out of 5 Benchmarks)",
        subtitle="Octagon DBMs prove all 5 invariants (differences & sums); Intervals miss relational invariants",
        labels=["Interval Domain", "Octagon Domain (DBM)"],
        values=[float(iv_proved), float(oc_proved)],
        y_label="Invariants Proved",
        out_path=out_dir / "domain_precision_proved.svg",
        colors=["#f59e0b", "#34d399"],
    )

    line_chart(
        title="Abstract Domain Transfer Cost: Interval O(n) vs. Octagon Closure O(n^3)",
        subtitle="Cubic Floyd-Warshall closure cost over 2n signed variables trades speed for relational precision",
        x_labels=[f"n={n}" for n in ns],
        series=[("Interval O(n) Ops", iv_ops), ("Octagon Closure O((2n)^3) Ops", oc_ops)],
        y_label="Primitive Relaxations per Closure",
        out_path=out_dir / "octagon_closure_scaling.svg",
    )

    return {
        "verification_suite": suite,
        "interval_proved_count": iv_proved,
        "octagon_proved_count": oc_proved,
        "scaling_ops": cost_bench,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
