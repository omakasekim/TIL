#!/usr/bin/env python3
"""SMT Theory Solver: Exact Rational Simplex for QF_LRA (Dutertre-de Moura).

Implements:
1. Exact-precision Dutertre-de Moura General Simplex over Q (fractions.Fraction):
   - Tableau s_i = sum_j a_ij * x_j with basic variables B and non-basic variables N
   - Incremental bound assertions (l_v <= v <= u_v)
   - Bland's anti-cycling pivot rule vs. Max-Violation pivot heuristic
   - Exact UNSAT conflict row extraction (Farkas-style certificate) when infeasible
2. Benchmarks comparing pivot counts on feasible & infeasible random LRA systems
   across variable/constraint counts (6..18 variables).
"""

from __future__ import annotations

import json
import random
import sys
from fractions import Fraction
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


class PivotLimitError(RuntimeError):
    """The pivot budget ran out before the system was decided."""


class LraSimplexSolver:
    """Exact rational Dutertre-de Moura Simplex solver for Linear Real Arithmetic."""

    def __init__(self, n_orig_vars: int) -> None:
        self.n_orig = n_orig_vars
        self.n_vars = n_orig_vars
        self.lower: Dict[int, Fraction] = {}
        self.upper: Dict[int, Fraction] = {}
        self.val: Dict[int, Fraction] = {v: Fraction(0) for v in range(n_orig_vars)}
        # Tableau: basic_var -> {non_basic_var: coeff}
        self.tableau: Dict[int, Dict[int, Fraction]] = {}
        self.basic: set[int] = set()
        self.non_basic: set[int] = set(range(n_orig_vars))
        self.pivots = 0
        # Slack variables written over the original ones, kept for checking conflicts
        self.definition: Dict[int, Dict[int, Fraction]] = {v: {v: Fraction(1)} for v in range(n_orig_vars)}

    def add_linear_constraint(
        self,
        coeffs: Dict[int, Fraction],
        lb: Optional[Fraction] = None,
        ub: Optional[Fraction] = None,
    ) -> int:
        """Add slack variable s = sum(c_j * x_j) with optional lb <= s <= ub."""
        s = self.n_vars
        self.n_vars += 1
        row: Dict[int, Fraction] = {}
        for v, c in coeffs.items():
            if c == 0:
                continue
            if v in self.basic:
                for nb, a_vj in self.tableau[v].items():
                    row[nb] = row.get(nb, Fraction(0)) + c * a_vj
            else:
                row[v] = row.get(v, Fraction(0)) + c
        row = {nb: c for nb, c in row.items() if c != 0}
        self.definition[s] = self._expand(coeffs)
        self.tableau[s] = row
        self.basic.add(s)
        self.val[s] = sum((c * self.val[nb] for nb, c in row.items()), Fraction(0))
        if lb is not None:
            self.assert_lower(s, lb)
        if ub is not None:
            self.assert_upper(s, ub)
        return s

    def assert_lower(self, v: int, bound: Fraction) -> bool:
        if v in self.lower and bound <= self.lower[v]:
            return True
        self.lower[v] = bound
        if v in self.upper and bound > self.upper[v]:
            return False  # check() reports the crossed bounds as the conflict
        if v in self.non_basic and self.val[v] < bound:
            self._update_non_basic(v, bound)
        return True

    def assert_upper(self, v: int, bound: Fraction) -> bool:
        if v in self.upper and bound >= self.upper[v]:
            return True
        self.upper[v] = bound
        if v in self.lower and bound < self.lower[v]:
            return False  # check() reports the crossed bounds as the conflict
        if v in self.non_basic and self.val[v] > bound:
            self._update_non_basic(v, bound)
        return True

    def _update_non_basic(self, nb: int, new_val: Fraction) -> None:
        delta = new_val - self.val[nb]
        self.val[nb] = new_val
        for b, row in self.tableau.items():
            coeff = row.get(nb)
            if coeff:
                self.val[b] += coeff * delta

    def _pivot_and_update(self, leave_b: int, enter_nb: int, target_val: Fraction) -> None:
        self.pivots += 1
        a_ij = self.tableau[leave_b][enter_nb]
        theta = (target_val - self.val[leave_b]) / a_ij
        self.val[leave_b] = target_val
        self.val[enter_nb] += theta

        # Update other basic variable values before row elimination
        for b, row in self.tableau.items():
            if b != leave_b and enter_nb in row:
                self.val[b] += row[enter_nb] * theta

        # Express enter_nb in terms of leave_b and remaining non-basics
        old_row = self.tableau.pop(leave_b)
        inv_a = Fraction(1) / a_ij
        new_row: Dict[int, Fraction] = {leave_b: inv_a}
        for nb, coeff in old_row.items():
            if nb != enter_nb:
                new_row[nb] = -coeff * inv_a

        # Substitute enter_nb in all other rows
        for b, row in self.tableau.items():
            c = row.pop(enter_nb, None)
            if c:
                for nb, nr_coeff in new_row.items():
                    updated = row.get(nb, Fraction(0)) + c * nr_coeff
                    if updated == 0:
                        row.pop(nb, None)
                    else:
                        row[nb] = updated

        self.tableau[enter_nb] = new_row
        self.basic.remove(leave_b)
        self.basic.add(enter_nb)
        self.non_basic.remove(enter_nb)
        self.non_basic.add(leave_b)

    def check(self, heuristic: str = "bland", max_pivots: int = 5000) -> Tuple[bool, Optional[int]]:
        """Check satisfiability. Returns (is_sat, conflict_var_or_None).

        Raises PivotLimitError when max_pivots is used up: that is not an UNSAT answer.
        """
        for v in self.lower:
            if v in self.upper and self.lower[v] > self.upper[v]:
                return False, v

        while True:
            violated: List[Tuple[Fraction, int, str]] = []
            for b in sorted(self.basic):
                if b in self.lower and self.val[b] < self.lower[b]:
                    violated.append((self.lower[b] - self.val[b], b, "low"))
                elif b in self.upper and self.val[b] > self.upper[b]:
                    violated.append((self.val[b] - self.upper[b], b, "high"))
            if not violated:
                return True, None

            if heuristic == "bland":
                _, b_var, kind = min(violated, key=lambda item: item[1])
            else:
                _, b_var, kind = max(violated, key=lambda item: (item[0], -item[1]))

            row = self.tableau[b_var]
            chosen_nb: Optional[int] = None
            for nb in sorted(row.keys()):
                a_ij = row[nb]
                if kind == "low":
                    can_inc = a_ij > 0 and (nb not in self.upper or self.val[nb] < self.upper[nb])
                    can_dec = a_ij < 0 and (nb not in self.lower or self.val[nb] > self.lower[nb])
                    if can_inc or can_dec:
                        chosen_nb = nb
                        break
                else:
                    can_dec = a_ij > 0 and (nb not in self.lower or self.val[nb] > self.lower[nb])
                    can_inc = a_ij < 0 and (nb not in self.upper or self.val[nb] < self.upper[nb])
                    if can_inc or can_dec:
                        chosen_nb = nb
                        break

            if chosen_nb is None:
                return False, b_var

            if self.pivots >= max_pivots:
                raise PivotLimitError(f"undecided after {self.pivots} pivots")
            target = self.lower[b_var] if kind == "low" else self.upper[b_var]
            self._pivot_and_update(b_var, chosen_nb, target)

    def _expand(self, coeffs: Dict[int, Fraction]) -> Dict[int, Fraction]:
        """Rewrite a linear form over the original variables."""
        out: Dict[int, Fraction] = {}
        for v, c in coeffs.items():
            for orig, d in self.definition[v].items():
                out[orig] = out.get(orig, Fraction(0)) + c * d
        return {v: c for v, c in out.items() if c != 0}

    def verify_conflict(self, v: int) -> bool:
        """Check the Farkas certificate for the conflict variable returned by check().

        Either the bounds of v cross, or v = sum(a_j * x_j) holds identically and the
        bounds of the x_j keep that sum strictly outside the bounds of v.
        """
        if v in self.lower and v in self.upper and self.lower[v] > self.upper[v]:
            return True
        row = self.tableau.get(v)
        if row is None or self._expand(row) != self.definition[v]:
            return False

        def extreme(largest: bool) -> Optional[Fraction]:
            total = Fraction(0)
            for nb, a in row.items():
                bounds = self.upper if (a > 0) == largest else self.lower
                if nb not in bounds:
                    return None
                total += a * bounds[nb]
            return total

        high, low = extreme(True), extreme(False)
        return (v in self.lower and high is not None and high < self.lower[v]) or (
            v in self.upper and low is not None and low > self.upper[v]
        )

    def verify_model(self, constraints: List[Tuple[Dict[int, Fraction], Optional[Fraction], Optional[Fraction]]]) -> bool:
        for coeffs, lb, ub in constraints:
            val = sum((c * self.val[v] for v, c in coeffs.items()), Fraction(0))
            if lb is not None and val < lb:
                return False
            if ub is not None and val > ub:
                return False
        return True


def _generate_lra_instance(
    n_vars: int,
    n_cons: int,
    satisfiable: bool,
    rng: random.Random,
) -> List[Tuple[Dict[int, Fraction], Optional[Fraction], Optional[Fraction]]]:
    """Generate a random sparse LRA system with a known witness (or forced conflict)."""
    witness = [Fraction(rng.randint(-5, 5), 2) for _ in range(n_vars)]
    constraints: List[Tuple[Dict[int, Fraction], Optional[Fraction], Optional[Fraction]]] = []
    for _ in range(n_cons):
        k = min(3, n_vars)
        chosen = rng.sample(range(n_vars), k)
        coeffs = {v: Fraction(rng.choice((-3, -2, -1, 1, 2, 3))) for v in chosen}
        val = sum((c * witness[v] for v, c in coeffs.items()), Fraction(0))
        if rng.random() < 0.5:
            constraints.append((coeffs, None, val + Fraction(rng.randint(0, 4))))
        else:
            constraints.append((coeffs, val - Fraction(rng.randint(0, 4)), None))
    if not satisfiable:
        # Add an exact contradiction: sum(x_i) <= W - 2 and sum(x_i) >= W + 2 via two constraints
        all_c = {v: Fraction(1) for v in range(min(4, n_vars))}
        s_val = sum((witness[v] for v in all_c), Fraction(0))
        constraints.append((all_c, None, s_val - Fraction(2)))
        constraints.append((all_c, s_val + Fraction(2), None))
    return constraints


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    configs = [(6, 12), (10, 20), (14, 28), (18, 36)]
    bland_sat_pivots: List[float] = []
    maxv_sat_pivots: List[float] = []
    unsat_pivots: List[float] = []
    bench: Dict[str, Dict[str, object]] = {}

    for nv, nc in configs:
        b_tot, m_tot, u_tot = 0, 0, 0
        trials = 10
        for t in range(trials):
            rng = random.Random(2026 + nv * 100 + t)
            cons_sat = _generate_lra_instance(nv, nc, True, rng)

            s_bland = LraSimplexSolver(nv)
            for c, lb, ub in cons_sat:
                s_bland.add_linear_constraint(c, lb, ub)
            ok_b, _ = s_bland.check("bland")
            assert ok_b and s_bland.verify_model(cons_sat)
            b_tot += s_bland.pivots

            s_maxv = LraSimplexSolver(nv)
            for c, lb, ub in cons_sat:
                s_maxv.add_linear_constraint(c, lb, ub)
            ok_m, _ = s_maxv.check("max_violation")
            assert ok_m and s_maxv.verify_model(cons_sat)
            m_tot += s_maxv.pivots

            cons_unsat = _generate_lra_instance(nv, nc, False, rng)
            s_u = LraSimplexSolver(nv)
            for c, lb, ub in cons_unsat:
                s_u.add_linear_constraint(c, lb, ub)
            ok_u, conflict = s_u.check("bland")
            assert (not ok_u) and (conflict is not None) and s_u.verify_conflict(conflict)
            u_tot += s_u.pivots

        avg_b = round(b_tot / trials, 2)
        avg_m = round(m_tot / trials, 2)
        avg_u = round(u_tot / trials, 2)
        bland_sat_pivots.append(avg_b)
        maxv_sat_pivots.append(avg_m)
        unsat_pivots.append(avg_u)
        bench[f"{nv}v/{nc}c"] = {
            "bland_sat_avg_pivots": avg_b,
            "max_viol_sat_avg_pivots": avg_m,
            "unsat_avg_pivots": avg_u,
        }

    grouped_bar_chart(
        title="Exact Rational LRA Simplex Pivots: Bland's Rule vs. Max-Violation",
        subtitle="Average pivots over 10 random sparse satisfiable Q-linear systems per size",
        categories=[f"{nv}v/{nc}c" for nv, nc in configs],
        series=[("Bland's Rule (Anti-Cycling)", bland_sat_pivots), ("Max-Violation Heuristic", maxv_sat_pivots)],
        y_label="Average Simplex Pivots",
        out_path=out_dir / "lra_simplex_pivots.svg",
    )

    bar_chart(
        title="Exact UNSAT Detection Cost in QF_LRA Simplex (Bland's Rule)",
        subtitle="Average pivots to derive an exact rational Farkas conflict row",
        labels=[f"{nv}v/{nc}c" for nv, nc in configs],
        values=unsat_pivots,
        y_label="Average Pivots to UNSAT",
        out_path=out_dir / "lra_unsat_pivots.svg",
        colors=["#38bdf8", "#34d399", "#f59e0b", "#f43f5e"],
    )

    return {"benchmarks": bench}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
