#!/usr/bin/env python3
"""Masters-Y1 Module 15: Automated Bug Finding — Fuzzing, Coverage-Guided & Concolic Execution.

Implements and benchmarks three automated test-generation engines on a multi-branch
target containing magic-value and linear-arithmetic path guards:
1. Black-Box Random Fuzzing: uniform random sampling over input space.
2. Coverage-Guided Greybox Fuzzing (AFL-style): edge-coverage bitmap, corpus queue,
   and bit/arithmetic/interesting-value mutations.
3. Concolic Execution (Dynamic Symbolic Execution): executes concretely while
   recording symbolic linear path constraints, negates unexplored branch guards,
   and solves them algebraically to reach deep magic-value bugs in O(#branches) runs.
"""

from __future__ import annotations

import json
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart

TOTAL_BRANCHES = 10  # 5 if-statements x 2 outcomes (True/False)


@dataclass(frozen=True)
class LinearExpr:
    """Symbolic linear expression: ax * x + ay * y + az * z + c."""
    ax: int = 0
    ay: int = 0
    az: int = 0
    c: int = 0

    def eval(self, x: int, y: int, z: int) -> int:
        return self.ax * x + self.ay * y + self.az * z + self.c


@dataclass(frozen=True)
class PathConstraint:
    expr: LinearExpr
    op: str        # "==" or ">="
    taken: bool    # True if branch condition held concretely


def target_program(x: int, y: int, z: int) -> Tuple[Set[int], bool, List[PathConstraint]]:
    """Target with 5 nested guards leading to a deep crash bug.

    Bug condition:
      B1: x >= 100
      B2: x == 314
      B3: y - x == 42          (y == 356)
      B4: z >= 500
      B5: 2*z - y == 844       (z == 600)
    """
    branches: Set[int] = set()
    trace: List[PathConstraint] = []
    crashed = False

    c1 = x >= 100
    branches.add(1 if c1 else -1)
    trace.append(PathConstraint(LinearExpr(ax=1, c=-100), ">=", c1))
    if c1:
        c2 = x == 314
        branches.add(2 if c2 else -2)
        trace.append(PathConstraint(LinearExpr(ax=1, c=-314), "==", c2))
        if c2:
            c3 = (y - x) == 42
            branches.add(3 if c3 else -3)
            trace.append(PathConstraint(LinearExpr(ax=-1, ay=1, c=-42), "==", c3))
            if c3:
                c4 = z >= 500
                branches.add(4 if c4 else -4)
                trace.append(PathConstraint(LinearExpr(az=1, c=-500), ">=", c4))
                if c4:
                    c5 = (2 * z - y) == 844
                    branches.add(5 if c5 else -5)
                    trace.append(PathConstraint(LinearExpr(ay=-1, az=2, c=-844), "==", c5))
                    if c5:
                        crashed = True

    return branches, crashed, trace


# ---------------------------------------------------------------------------
# 1. Black-Box Random Fuzzer
# ---------------------------------------------------------------------------

def run_random_fuzzer(budget: int = 1000, seed: int = 42) -> Tuple[List[float], Optional[int]]:
    rng = random.Random(seed)
    seen: Set[int] = set()
    cov_curve: List[float] = []
    crash_at: Optional[int] = None
    checkpoints = {10, 50, 200, budget}

    for step in range(1, budget + 1):
        x = rng.randint(0, 1000)
        y = rng.randint(0, 1000)
        z = rng.randint(0, 1000)
        br, crashed, _ = target_program(x, y, z)
        seen |= br
        if crashed and crash_at is None:
            crash_at = step
        if step in checkpoints:
            cov_curve.append(round(len(seen) / TOTAL_BRANCHES * 100.0, 1))
    return cov_curve, crash_at


# ---------------------------------------------------------------------------
# 2. Coverage-Guided Greybox Fuzzer (AFL-style)
# ---------------------------------------------------------------------------

def mutate_input(inp: Tuple[int, int, int], rng: random.Random) -> Tuple[int, int, int]:
    vals = list(inp)
    idx = rng.randrange(3)
    mode = rng.randrange(3)
    if mode == 0:
        vals[idx] = max(0, min(1000, vals[idx] + rng.choice([-16, -4, -1, 1, 4, 16])))
    elif mode == 1:
        vals[idx] = max(0, min(1000, vals[idx] ^ (1 << rng.randrange(10))))
    else:
        vals[idx] = rng.randint(0, 1000)
    return (vals[0], vals[1], vals[2])


def run_greybox_fuzzer(budget: int = 1000, seed: int = 42) -> Tuple[List[float], Optional[int]]:
    rng = random.Random(seed)
    corpus: List[Tuple[int, int, int]] = [(0, 0, 0)]
    seen: Set[int] = set()
    cov_curve: List[float] = []
    crash_at: Optional[int] = None
    checkpoints = {10, 50, 200, budget}

    for step in range(1, budget + 1):
        parent = rng.choice(corpus)
        cand = mutate_input(parent, rng)
        br, crashed, _ = target_program(*cand)
        if not br.issubset(seen):
            seen |= br
            corpus.append(cand)
        if crashed and crash_at is None:
            crash_at = step
        if step in checkpoints:
            cov_curve.append(round(len(seen) / TOTAL_BRANCHES * 100.0, 1))
    return cov_curve, crash_at


# ---------------------------------------------------------------------------
# 3. Concolic Execution Engine (Dynamic Symbolic Execution + Linear Solver)
# ---------------------------------------------------------------------------

def solve_path_constraints(constraints: List[PathConstraint]) -> Optional[Tuple[int, int, int]]:
    """Pure-Python exact triangular solver for linear integer path constraints."""
    x: Optional[int] = None
    y: Optional[int] = None
    z: Optional[int] = None

    # First pass: solve equality constraints in variable dependency order (x -> y -> z)
    for pc in constraints:
        if pc.op == "==" and pc.taken:
            e = pc.expr
            if e.ay == 0 and e.az == 0 and e.ax != 0:
                if (-e.c) % e.ax != 0:
                    return None
                x = (-e.c) // e.ax
            elif e.az == 0 and e.ay != 0 and (x is not None or e.ax == 0):
                rem = -(e.ax * (x or 0) + e.c)
                if rem % e.ay != 0:
                    return None
                y = rem // e.ay
            elif e.az != 0 and (x is not None or e.ax == 0) and (y is not None or e.ay == 0):
                rem = -(e.ax * (x or 0) + e.ay * (y or 0) + e.c)
                if rem % e.az != 0:
                    return None
                z = rem // e.az

    # Second pass: satisfy >= / < inequalities for any unconstrained variables
    xv = x if x is not None else 0
    yv = y if y is not None else 0
    zv = z if z is not None else 0

    for pc in constraints:
        e = pc.expr
        if pc.op == ">=":
            val = e.eval(xv, yv, zv)
            if pc.taken and val < 0:
                if e.ax > 0 and x is None:
                    xv = (-e.c + e.ax - 1) // e.ax
                elif e.az > 0 and z is None:
                    zv = (-e.c + e.az - 1) // e.az
            elif (not pc.taken) and val >= 0:
                if e.ax > 0 and x is None:
                    xv = (-e.c) // e.ax - 1
                elif e.az > 0 and z is None:
                    zv = (-e.c) // e.az - 1
        elif pc.op == "==" and not pc.taken:
            if e.eval(xv, yv, zv) == 0:
                if e.ax != 0 and x is None:
                    xv += 1
                elif e.ay != 0 and y is None:
                    yv += 1
                elif e.az != 0 and z is None:
                    zv += 1

    # Verify all constraints hold concretely
    for pc in constraints:
        val = pc.expr.eval(xv, yv, zv)
        ok = (val == 0) if pc.op == "==" else (val >= 0)
        if ok != pc.taken:
            return None
    return (xv, yv, zv)


def run_concolic_engine(budget: int = 1000) -> Tuple[List[float], Optional[int], int]:
    worklist: List[Tuple[int, int, int]] = [(0, 0, 0)]
    tried_inputs: Set[Tuple[int, int, int]] = set()
    seen: Set[int] = set()
    crash_at: Optional[int] = None
    steps = 0
    cov_at_step: Dict[int, float] = {}

    while worklist and steps < budget:
        inp = worklist.pop(0)
        if inp in tried_inputs:
            continue
        tried_inputs.add(inp)
        steps += 1
        br, crashed, trace = target_program(*inp)
        seen |= br
        if crashed and crash_at is None:
            crash_at = steps
        cov_at_step[steps] = round(len(seen) / TOTAL_BRANCHES * 100.0, 1)

        # Negate each branch condition in the path prefix and solve for new inputs
        for idx in range(len(trace)):
            prefix = list(trace[:idx])
            negated = PathConstraint(trace[idx].expr, trace[idx].op, not trace[idx].taken)
            sol = solve_path_constraints(prefix + [negated])
            if sol is not None and sol not in tried_inputs:
                worklist.append(sol)

    final_cov = round(len(seen) / TOTAL_BRANCHES * 100.0, 1)
    cov_curve = [cov_at_step.get(cp, final_cov) for cp in (10, 50, 200, budget)]
    return cov_curve, crash_at, steps


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    r_cov, r_crash = run_random_fuzzer(budget=1000, seed=42)
    g_cov, g_crash = run_greybox_fuzzer(budget=1000, seed=42)
    c_cov, c_crash, c_total = run_concolic_engine(budget=1000)

    line_chart(
        title="Branch Coverage vs. Execution Budget: Random vs. Greybox vs. Concolic",
        subtitle="Concolic constraint solving reaches 100% branch coverage in <10 executions",
        x_labels=["10 Runs", "50 Runs", "200 Runs", "1000 Runs"],
        series=[
            ("Random Fuzzing (%)", r_cov),
            ("Greybox Fuzzing (%)", g_cov),
            ("Concolic Execution (%)", c_cov),
        ],
        y_label="Branch Coverage (%)",
        out_path=out_dir / "fuzz_branch_coverage.svg",
    )

    bar_chart(
        title="Executions Required to Trigger Deep Magic-Value Bug (Cap = 1000)",
        subtitle="Pure fuzzing stalls at equality guards (x==314, y-x==42); concolic solves directly",
        labels=["Random (Not Found)", "Greybox (Not Found)", "Concolic (Found)"],
        values=[
            float(r_crash if r_crash is not None else 1000),
            float(g_crash if g_crash is not None else 1000),
            float(c_crash if c_crash is not None else 1000),
        ],
        y_label="Executions to Crash",
        out_path=out_dir / "fuzz_inputs_to_bug.svg",
        colors=["#f43f5e", "#f59e0b", "#34d399"],
    )

    return {
        "coverage_pct_at_10_50_200_1000": {
            "random": r_cov,
            "greybox": g_cov,
            "concolic": c_cov,
        },
        "crash_found_at_run": {
            "random": r_crash,
            "greybox": g_crash,
            "concolic": c_crash,
            "concolic_total_explored": c_total,
        },
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
