#!/usr/bin/env python3
"""Information Flow Control: Volpano-Smith Security Type System & Noninterference.

Implements:
1. Imperative AST (Assign, If, While, Seq) with concrete interpreter.
2. Security lattice L < H and two static analyzers:
   - Explicit-Only Taint Analysis (ignores program counter `pc` label -> misses implicit flows!)
   - Volpano-Smith-Irvine (VSI) Security Type System tracking `pc` label (sound for
     termination-insensitive noninterference).
3. Semantic Noninterference Oracle testing pairs of Low-equivalent initial states
   (same Low inputs, differing High inputs) to detect actual Low-output leaks.
4. Benchmark across 8 programs (safe, explicit leaks, implicit branch/loop leaks,
   dead-branch benign flows) measuring False Negatives (missed leaks) & False Positives.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart

LOW = 0
HIGH = 1


# ---------------------------------------------------------------------------
# 1. Expressions & Statements AST
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Const:
    val: int


@dataclass(frozen=True)
class Var:
    name: str


@dataclass(frozen=True)
class BinOp:
    op: str  # "+", "-", "==", ">", "<"
    left: Expr
    right: Expr


Expr = Union[Const, Var, BinOp]


@dataclass(frozen=True)
class Assign:
    var: str
    expr: Expr


@dataclass(frozen=True)
class IfStmt:
    cond: Expr
    then_body: List[Stmt]
    else_body: List[Stmt]


@dataclass(frozen=True)
class WhileStmt:
    cond: Expr
    body: List[Stmt]


Stmt = Union[Assign, IfStmt, WhileStmt]


# ---------------------------------------------------------------------------
# 2. Concrete Semantics & Semantic Noninterference Oracle
# ---------------------------------------------------------------------------

def eval_expr(expr: Expr, state: Dict[str, int]) -> int:
    if isinstance(expr, Const):
        return expr.val
    if isinstance(expr, Var):
        return state.get(expr.name, 0)
    lv = eval_expr(expr.left, state)
    rv = eval_expr(expr.right, state)
    if expr.op == "+":
        return lv + rv
    if expr.op == "-":
        return lv - rv
    if expr.op == "==":
        return 1 if lv == rv else 0
    if expr.op == ">":
        return 1 if lv > rv else 0
    if expr.op == "<":
        return 1 if lv < rv else 0
    raise ValueError(expr.op)


class _OutOfSteps(Exception):
    """The program used up its step budget, so it is taken as not terminating."""


def exec_stmts(stmts: List[Stmt], state: Dict[str, int], max_steps: int = 200) -> Optional[Dict[str, int]]:
    """Run a program and return its final state, or None if it does not finish in `max_steps`."""
    st = dict(state)
    steps = [0]

    def step() -> None:
        steps[0] += 1
        if steps[0] > max_steps:
            raise _OutOfSteps

    def run_block(block: List[Stmt]) -> None:
        for s in block:
            step()
            if isinstance(s, Assign):
                st[s.var] = eval_expr(s.expr, st)
            elif isinstance(s, IfStmt):
                if eval_expr(s.cond, st) != 0:
                    run_block(s.then_body)
                else:
                    run_block(s.else_body)
            elif isinstance(s, WhileStmt):
                while eval_expr(s.cond, st) != 0:
                    step()
                    run_block(s.body)

    try:
        run_block(stmts)
    except _OutOfSteps:
        return None
    return st


def is_semantically_noninterfering(
    prog: List[Stmt],
    labels: Dict[str, int],
) -> bool:
    """Test whether Low outputs are invariant across differing High inputs.

    Termination-insensitive: a run that does not finish has no output and is left out.
    """
    low_vars = [v for v, lbl in labels.items() if lbl == LOW]
    high_vars = [v for v, lbl in labels.items() if lbl == HIGH]

    for low_seed in (0, 1, 3):
        base = {v: low_seed for v in low_vars}
        observed_low_out: Tuple[int, ...] | None = None
        for high_val in (0, 1, 2, 5):
            init = dict(base)
            for hv in high_vars:
                init[hv] = high_val
            final = exec_stmts(prog, init)
            if final is None:
                continue
            low_tuple = tuple(final.get(v, 0) for v in low_vars)
            if observed_low_out is None:
                observed_low_out = low_tuple
            elif low_tuple != observed_low_out:
                return False
    return True


# ---------------------------------------------------------------------------
# 3. Static Information-Flow Checkers (Explicit-Only vs. Volpano-Smith PC)
# ---------------------------------------------------------------------------

def expr_level(expr: Expr, labels: Dict[str, int]) -> int:
    if isinstance(expr, Const):
        return LOW
    if isinstance(expr, Var):
        return labels.get(expr.name, LOW)
    return max(expr_level(expr.left, labels), expr_level(expr.right, labels))


def check_volpano_smith(prog: List[Stmt], labels: Dict[str, int], track_pc: bool = True) -> bool:
    """Return True if program type-checks as secure (no High -> Low flow)."""
    def check_block(block: List[Stmt], pc: int) -> bool:
        for s in block:
            if isinstance(s, Assign):
                rhs = expr_level(s.expr, labels)
                lhs = labels.get(s.var, LOW)
                eff = max(rhs, pc) if track_pc else rhs
                if eff > lhs:
                    return False
            elif isinstance(s, IfStmt):
                cond_lvl = expr_level(s.cond, labels)
                next_pc = max(pc, cond_lvl) if track_pc else LOW
                if not check_block(s.then_body, next_pc) or not check_block(s.else_body, next_pc):
                    return False
            elif isinstance(s, WhileStmt):
                cond_lvl = expr_level(s.cond, labels)
                next_pc = max(pc, cond_lvl) if track_pc else LOW
                if not check_block(s.body, next_pc):
                    return False
        return True

    return check_block(prog, LOW)


def build_benchmark_suite() -> List[Tuple[str, List[Stmt], Dict[str, int]]]:
    labels = {"l": LOW, "l2": LOW, "h": HIGH, "h2": HIGH}
    return [
        # 1. Safe: low-to-low + low-to-high
        ("safe_low_to_high", [Assign("l2", BinOp("+", Var("l"), Const(1))), Assign("h2", Var("l"))], labels),
        # 2. Safe: high-to-high branch
        ("safe_high_branch", [IfStmt(BinOp(">", Var("h"), Const(0)), [Assign("h2", Const(1))], [Assign("h2", Const(2))])], labels),
        # 3. Explicit leak: l := h
        ("explicit_direct", [Assign("l", Var("h"))], labels),
        # 4. Explicit leak via arithmetic: l := h + l2
        ("explicit_arith", [Assign("l", BinOp("+", Var("h"), Var("l2")))], labels),
        # 5. Implicit leak via branch: if h > 0 then l := 1 else l := 0
        ("implicit_branch", [IfStmt(BinOp(">", Var("h"), Const(0)), [Assign("l", Const(1))], [Assign("l", Const(0))])], labels),
        # 6. Implicit leak via single-arm branch: l := 0; if h == 1 then l := 1
        ("implicit_single_arm", [Assign("l", Const(0)), IfStmt(BinOp("==", Var("h"), Const(1)), [Assign("l", Const(1))], [])], labels),
        # 7. Implicit leak via loop count: l := 0; while h > 0 { h := h - 1; l := l + 1 }
        ("implicit_loop_leak", [Assign("l", Const(0)), WhileStmt(BinOp(">", Var("h"), Const(0)), [Assign("h", BinOp("-", Var("h"), Const(1))), Assign("l", BinOp("+", Var("l"), Const(1)))])], labels),
        # 8. Benign semantic noninterference rejected by conservative VSI: if h > 0 then l := 5 else l := 5
        ("benign_constant_both_arms", [IfStmt(BinOp(">", Var("h"), Const(0)), [Assign("l", Const(5))], [Assign("l", Const(5))])], labels),
    ]


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    suite = build_benchmark_suite()
    exp_fn = exp_fp = exp_tp = 0
    vsi_fn = vsi_fp = vsi_tp = 0
    details: Dict[str, Dict[str, object]] = {}

    for name, prog, labels in suite:
        sem_safe = is_semantically_noninterfering(prog, labels)
        exp_safe = check_volpano_smith(prog, labels, track_pc=False)
        vsi_safe = check_volpano_smith(prog, labels, track_pc=True)

        # Positive = Leak detected (not safe)
        actual_leak = not sem_safe
        if actual_leak:
            if not exp_safe:
                exp_tp += 1
            else:
                exp_fn += 1
            if not vsi_safe:
                vsi_tp += 1
            else:
                vsi_fn += 1
        else:
            if not exp_safe:
                exp_fp += 1
            if not vsi_safe:
                vsi_fp += 1

        details[name] = {
            "semantically_safe": sem_safe,
            "explicit_only_accepts": exp_safe,
            "volpano_smith_accepts": vsi_safe,
        }

    grouped_bar_chart(
        title="Information Flow Analysis: Explicit-Only Taint vs. Volpano-Smith (PC-Tracked)",
        subtitle="Across 8 programs (5 real leaks, 3 safe): VSI achieves 0 False Negatives (sound noninterference)",
        categories=["Leaks Caught (TP)", "Missed Leaks (FN)", "Conservative Rejects (FP)"],
        series=[
            ("Explicit-Only Taint", [float(exp_tp), float(exp_fn), float(exp_fp)]),
            ("Volpano-Smith (Sound)", [float(vsi_tp), float(vsi_fn), float(vsi_fp)]),
        ],
        y_label="Program Count",
        out_path=out_dir / "ifc_soundness_comparison.svg",
    )

    return {
        "summary": {
            "explicit_only": {"tp": exp_tp, "fn_unsound": exp_fn, "fp": exp_fp},
            "volpano_smith": {"tp": vsi_tp, "fn_unsound": vsi_fn, "fp": vsi_fp},
        },
        "programs": details,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
