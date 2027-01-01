#!/usr/bin/env python3
"""Program Synthesis: CEGIS (Counterexample-Guided Inductive Synthesis) for SyGuS.

Implements:
1. Bottom-Up Enumerative Synthesizer with Observational Equivalence (OE) pruning
   over a SyGuS expression grammar (variables, constants, arithmetic & bit-vector ops).
2. Exact bounded-domain Verifier returning either VERIFIED or a concrete counterexample
   input tuple that falsifies the candidate program.
3. Full CEGIS loop synthesizing 4 canonical SyGuS tasks:
   - `max2(x, y)` (conditional linear integer arithmetic)
   - `abs_val(x)` (signed absolute value)
   - `clear_lsb(x)` (bit-vector hack `x & (x - 1)`)
   - `diff_nonneg(x, y)` (`max(0, x - y)`)
4. Benchmark comparing Naive Enumeration (no OE pruning) vs. Observational-Equivalence
   CEGIS in total candidate ASTs evaluated.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


@dataclass(frozen=True)
class Expr:
    op: str
    args: Tuple[Expr, ...] = ()

    def pretty(self) -> str:
        if not self.args:
            return self.op
        if self.op == "neg":
            return f"(-{self.args[0].pretty()})"
        if self.op == "ite":
            return f"ite({self.args[0].pretty()} >= 0, {self.args[1].pretty()}, {self.args[2].pretty()})"
        return f"({self.args[0].pretty()} {self.op} {self.args[1].pretty()})"


def eval_expr(expr: Expr, env: Tuple[int, ...]) -> int:
    op = expr.op
    if op == "x":
        return env[0]
    if op == "y":
        return env[1]
    if op == "0":
        return 0
    if op == "1":
        return 1
    if op == "neg":
        return -eval_expr(expr.args[0], env)
    a = eval_expr(expr.args[0], env)
    b = eval_expr(expr.args[1], env)
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "&":
        return a & b
    if op == "|":
        return a | b
    if op == "^":
        return a ^ b
    if op == "ite":
        c = eval_expr(expr.args[2], env)
        return b if a >= 0 else c
    raise ValueError(f"Unknown op: {op}")


def synthesize_bottom_up(
    examples: List[Tuple[Tuple[int, ...], int]],
    terminals: List[str],
    binary_ops: List[str],
    allow_neg: bool,
    allow_ite: bool,
    max_height: int,
    use_oe_pruning: bool,
) -> Tuple[Optional[Expr], int]:
    """Bottom-up enumerator with optional Observational Equivalence (OE) pruning."""
    inputs = [ex[0] for ex in examples]
    target_sig = tuple(ex[1] for ex in examples)
    evaluated = 0

    seen_sigs: set[Tuple[int, ...]] = set()
    bank: List[Expr] = []

    def try_add(expr: Expr) -> Optional[Expr]:
        nonlocal evaluated
        evaluated += 1
        sig = tuple(eval_expr(expr, inp) for inp in inputs)
        if sig == target_sig:
            return expr
        if use_oe_pruning:
            if sig in seen_sigs:
                return None
            seen_sigs.add(sig)
        bank.append(expr)
        return None

    # Height 0: terminals
    for t in terminals:
        found = try_add(Expr(t))
        if found is not None:
            return found, evaluated

    # Heights 1..max_height. A tuple of operands that were all in the bank before the
    # previous level was already combined there, so each AST is evaluated exactly once.
    combined = 0
    for _ in range(max_height):
        prev = list(bank)
        size = len(prev)
        if allow_neg:
            for e in prev[combined:]:
                found = try_add(Expr("neg", (e,)))
                if found is not None:
                    return found, evaluated
        for op in binary_ops:
            for i1, e1 in enumerate(prev):
                for e2 in prev[0 if i1 >= combined else combined:]:
                    if op in ("+", "&", "|", "^") and e1.pretty() > e2.pretty():
                        continue
                    found = try_add(Expr(op, (e1, e2)))
                    if found is not None:
                        return found, evaluated
        if allow_ite:
            for ic, c in enumerate(prev):
                for it, t_br in enumerate(prev):
                    for f_br in prev[0 if max(ic, it) >= combined else combined:]:
                        if t_br == f_br:
                            continue
                        found = try_add(Expr("ite", (c, t_br, f_br)))
                        if found is not None:
                            return found, evaluated
        combined = size
    return None, evaluated


def cegis_synthesize(
    spec: Callable[[Tuple[int, ...]], int],
    domain: List[Tuple[int, ...]],
    terminals: List[str],
    binary_ops: List[str],
    allow_neg: bool = False,
    allow_ite: bool = False,
    max_height: int = 2,
    use_oe_pruning: bool = True,
) -> Tuple[Optional[Expr], int, int]:
    """Run CEGIS loop: Synthesize on E -> Verify on domain -> Add counterexample."""
    examples: List[Tuple[Tuple[int, ...], int]] = [(domain[0], spec(domain[0]))]
    total_asts = 0
    rounds = 0

    while rounds < 20:
        rounds += 1
        cand, asts = synthesize_bottom_up(
            examples, terminals, binary_ops, allow_neg, allow_ite, max_height, use_oe_pruning
        )
        total_asts += asts
        if cand is None:
            return None, rounds, total_asts
        # Verification oracle over full domain
        cex: Optional[Tuple[int, ...]] = None
        for inp in domain:
            if eval_expr(cand, inp) != spec(inp):
                cex = inp
                break
        if cex is None:
            return cand, rounds, total_asts
        examples.append((cex, spec(cex)))
    return None, rounds, total_asts


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    dom_1d = [(x,) for x in range(-8, 9)]
    dom_1d_pos = [(x,) for x in range(0, 32)]
    dom_2d = [(x, y) for x in range(-4, 5) for y in range(-4, 5)]

    tasks = [
        ("abs_val", lambda e: abs(e[0]), dom_1d, ["x", "0"], [], True, True, 2),
        ("max2", lambda e: max(e[0], e[1]), dom_2d, ["x", "y"], ["-"], False, True, 2),
        ("clear_lsb", lambda e: e[0] & (e[0] - 1), dom_1d_pos, ["x", "1"], ["-", "&", "|", "^"], False, False, 2),
        ("diff_nonneg", lambda e: max(0, e[0] - e[1]), dom_2d, ["x", "y", "0"], ["-"], False, True, 2),
    ]

    oe_asts: List[float] = []
    naive_asts: List[float] = []
    cegis_rounds: List[float] = []
    bench: Dict[str, Dict[str, object]] = {}

    for name, spec, dom, terms, bops, neg, ite, mh in tasks:
        prog_oe, r_oe, a_oe = cegis_synthesize(spec, dom, terms, bops, neg, ite, mh, use_oe_pruning=True)
        prog_nv, r_nv, a_nv = cegis_synthesize(spec, dom, terms, bops, neg, ite, mh, use_oe_pruning=False)
        assert prog_oe is not None and prog_nv is not None
        for inp in dom:
            assert eval_expr(prog_oe, inp) == spec(inp)
        oe_asts.append(float(a_oe))
        naive_asts.append(float(a_nv))
        cegis_rounds.append(float(r_oe))
        bench[name] = {
            "synthesized_program": prog_oe.pretty(),
            "cegis_rounds": r_oe,
            "oe_pruned_asts": a_oe,
            "naive_asts": a_nv,
            "pruning_speedup_x": round(a_nv / max(1, a_oe), 2),
        }

    grouped_bar_chart(
        title="SyGuS CEGIS Search Cost: Naive Enumeration vs. Observational Equivalence",
        subtitle="Total candidate ASTs evaluated across all CEGIS rounds until full-domain verification",
        categories=[t[0] for t in tasks],
        series=[("Naive Enumeration", naive_asts), ("OE-Pruned CEGIS", oe_asts)],
        y_label="Candidate ASTs Evaluated",
        out_path=out_dir / "cegis_oe_pruning_asts.svg",
    )

    bar_chart(
        title="CEGIS Counterexample Rounds Required for Exact Verification",
        subtitle="Each round adds 1 counterexample from the verifier to converge on a universally valid program",
        labels=[t[0] for t in tasks],
        values=cegis_rounds,
        y_label="CEGIS Rounds",
        out_path=out_dir / "cegis_rounds_per_task.svg",
        colors=["#38bdf8", "#34d399", "#f59e0b", "#a78bfa"],
    )

    return {"benchmarks": bench}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
