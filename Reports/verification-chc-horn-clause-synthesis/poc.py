#!/usr/bin/env python3
"""Constrained Horn Clauses (CHC) & ICE-Learning Loop Invariant Synthesis.

Implements:
1. CHC encoding of imperative programs as three Horn rules over unknown
   invariant predicate Inv(x, y):
   - Fact (Init):  init(x, y) => Inv(x, y)
   - Inductive:    Inv(x, y) & step(x, y, x', y') => Inv(x', y')
   - Query (Bad):  Inv(x, y) & bad(x, y) => False
2. ICE (Implication Counterexample) Learning Teacher-Learner Loop:
   - Learner synthesizes a conjunctive linear-inequality invariant over
     octagonal predicates {a*x + b*y <= c | a,b in {-1, 0, 1}} consistent with
     Positive (+), Negative (-), and Implication (s -> s') samples.
   - Teacher verifies the 3 CHC clauses over a bounded domain and returns
     either VERIFIED or a counterexample (positive if Init fails, negative if
     Query fails, or implication pair (s, s') if Inductiveness fails).
3. Benchmarks: measures ICE synthesis rounds & synthesized invariants across
   4 classic CHC verification benchmarks (counter-sum, lockstep-dual,
   bounded-diff, and an unsafe program where a true bug trace is found).
"""

from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart

State = Tuple[int, int]


@dataclass(frozen=True)
class LinearPred:
    """Octagonal linear predicate: a*x + b*y <= c."""

    a: int
    b: int
    c: int

    def holds(self, s: State) -> bool:
        return self.a * s[0] + self.b * s[1] <= self.c

    def pretty(self) -> str:
        terms = []
        if self.a == 1:
            terms.append("x")
        elif self.a == -1:
            terms.append("-x")
        elif self.a != 0:
            terms.append(f"{self.a}x")
        if self.b == 1:
            terms.append("+ y" if terms else "y")
        elif self.b == -1:
            terms.append("- y" if terms else "-y")
        elif self.b != 0:
            terms.append(f"{self.b:+d}y" if terms else f"{self.b}y")
        lhs = " ".join(terms) if terms else "0"
        return f"{lhs} <= {self.c}"


@dataclass
class CHCProblem:
    name: str
    domain_x: range
    domain_y: range
    init: Callable[[State], bool]
    step: Callable[[State], List[State]]  # transition relation s -> [s', ...]
    bad: Callable[[State], bool]


@dataclass
class CHCResult:
    name: str
    status: str  # "SAFE" or "UNSAFE"
    rounds: int
    pos_samples: int
    neg_samples: int
    imp_samples: int
    invariant_str: str
    elapsed_ms: float


def _build_candidate_pool(prob: CHCProblem) -> List[LinearPred]:
    """Generate octagonal linear predicates a*x + b*y <= c over the problem domain."""
    xs = list(prob.domain_x)
    ys = list(prob.domain_y)
    dirs = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)]
    pool: List[LinearPred] = []
    for a, b in dirs:
        vals = sorted({a * x + b * y for x in xs for y in ys})
        for c in vals:
            pool.append(LinearPred(a, b, c))
    return pool


def _strongest_conjunction(
    pool: Sequence[LinearPred],
    pos: Sequence[State],
    neg: Sequence[State],
    imp: Sequence[Tuple[State, State]],
) -> Optional[List[LinearPred]]:
    """Return the strongest octagon consistent with the samples, or None if no octagon is.

    Every consistent conjunction contains all positive states, so any (s, s') whose s
    lies in the strongest octagon forces s' to be positive as well. Once no implication
    adds a state, the octagon is the least consistent one: if it still admits a negative
    state, every weaker conjunction does too.
    """
    must_hold = list(pos)
    while True:
        tightest: Dict[Tuple[int, int], LinearPred] = {}
        for p in pool:
            if all(p.holds(s) for s in must_hold):
                cur = tightest.get((p.a, p.b))
                if cur is None or p.c < cur.c:
                    tightest[(p.a, p.b)] = p
        octagon = list(tightest.values())
        forced = {
            sp
            for s, sp in imp
            if all(p.holds(s) for p in octagon) and not all(p.holds(sp) for p in octagon)
        }
        if not forced:
            break
        must_hold.extend(sorted(forced))
    if any(all(p.holds(s) for p in octagon) for s in neg):
        return None
    return octagon


def _synthesize_conjunction(
    pool: Sequence[LinearPred],
    pos: Sequence[State],
    neg: Sequence[State],
    imp: Sequence[Tuple[State, State]],
) -> Optional[List[LinearPred]]:
    """ICE Learner: find a short conjunction of predicates satisfying all (+, -, ->) samples.

    A greedy cover keeps the invariant short. Where the greedy choice gets stuck, the
    strongest consistent octagon is used, so None means that no octagon fits the samples.
    """
    # Filter predicates that hold on ALL positive samples
    valid_preds = [p for p in pool if all(p.holds(s) for s in pos)]

    # Greedy set-cover over negative samples, then enforce implication closure!
    chosen: List[LinearPred] = []
    uncovered_neg = set(neg)

    while uncovered_neg:
        # Pick predicate covering maximum uncovered negative samples without violating implications
        best_p: Optional[LinearPred] = None
        best_score = -1
        for p in valid_preds:
            if p in chosen:
                continue
            cov = sum(1 for s in uncovered_neg if not p.holds(s))
            if cov == 0:
                continue
            # Prefer predicates that don't break existing implications (s -> s' where p(s) and not p(s'))
            imp_breaks = sum(1 for s, sp in imp if p.holds(s) and not p.holds(sp))
            score = cov * 10 - imp_breaks * 15
            if score > best_score:
                best_score = score
                best_p = p
        if best_p is None:
            return _strongest_conjunction(pool, pos, neg, imp)
        chosen.append(best_p)
        uncovered_neg = {s for s in uncovered_neg if best_p.holds(s)}

    # Check implication closure: if any (s, s') has Inv(s) == True and Inv(s') == False,
    # try adding a predicate that falsifies s (excludes s from Inv) while keeping all pos true!
    def inv_holds(s: State) -> bool:
        return all(p.holds(s) for p in chosen)

    for _ in range(16):
        broken = [(s, sp) for (s, sp) in imp if inv_holds(s) and not inv_holds(sp)]
        if not broken:
            return chosen
        s_bad, _ = broken[0]
        # Find a predicate holding on all pos that falsifies s_bad and minimizes new breaks
        cands = [p for p in valid_preds if p not in chosen and not p.holds(s_bad)]
        if not cands:
            return _strongest_conjunction(pool, pos, neg, imp)
        best_fix = min(
            cands,
            key=lambda p: sum(1 for a, b in imp if inv_holds(a) and p.holds(a) and not (inv_holds(b) and p.holds(b))),
        )
        chosen.append(best_fix)

    if all((not inv_holds(s)) or inv_holds(sp) for s, sp in imp):
        return chosen
    return _strongest_conjunction(pool, pos, neg, imp)


def _no_invariant_str(status: str) -> str:
    """Say why no invariant was returned; only UNSAFE has a reachable bad state."""
    if status == "UNSAFE":
        return "NONE (Counterexample reachable)"
    return "NONE (No octagonal invariant found)"


def solve_chc_ice(prob: CHCProblem, max_rounds: int = 40) -> CHCResult:
    """Run ICE-based CHC solver returning either a verified inductive invariant or UNSAFE."""
    t0 = time.perf_counter()
    all_states = [(x, y) for x in prob.domain_x for y in prob.domain_y]
    pool = _build_candidate_pool(prob)

    pos: List[State] = []
    neg: List[State] = []
    imp: List[Tuple[State, State]] = []

    # Quick BFS reachability check only when learner cannot separate (confirms true UNSAFE)
    def is_truly_unsafe() -> bool:
        visited = set(s for s in all_states if prob.init(s))
        frontier = list(visited)
        while frontier:
            cur = frontier.pop(0)
            if prob.bad(cur):
                return True
            for nxt in prob.step(cur):
                if nxt[0] in prob.domain_x and nxt[1] in prob.domain_y and nxt not in visited:
                    visited.add(nxt)
                    frontier.append(nxt)
        return False

    # Start with Inv = True (empty conjunction)
    inv: List[LinearPred] = []
    for rnd in range(1, max_rounds + 1):
        def inv_holds(s: State) -> bool:
            return all(p.holds(s) for p in inv)

        # Teacher check 1: Init => Inv
        cex_init = next((s for s in all_states if prob.init(s) and not inv_holds(s)), None)
        if cex_init is not None:
            pos.append(cex_init)
        else:
            # Teacher check 2: Inv & Bad => False
            cex_bad = next((s for s in all_states if inv_holds(s) and prob.bad(s)), None)
            if cex_bad is not None:
                neg.append(cex_bad)
            else:
                # Teacher check 3: Inv(s) & Step(s, s') => Inv(s')
                cex_imp: Optional[Tuple[State, State]] = None
                for s in all_states:
                    if not inv_holds(s):
                        continue
                    for sp in prob.step(s):
                        if sp[0] in prob.domain_x and sp[1] in prob.domain_y and not inv_holds(sp):
                            cex_imp = (s, sp)
                            break
                    if cex_imp is not None:
                        break
                if cex_imp is None:
                    # All 3 CHC clauses verified!
                    inv_str = " AND ".join(p.pretty() for p in inv) if inv else "True"
                    return CHCResult(
                        name=prob.name,
                        status="SAFE",
                        rounds=rnd,
                        pos_samples=len(pos),
                        neg_samples=len(neg),
                        imp_samples=len(imp),
                        invariant_str=inv_str,
                        elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 3),
                    )
                imp.append(cex_imp)

        # Learner synthesizes new candidate invariant from (+, -, ->) samples
        new_inv = _synthesize_conjunction(pool, pos, neg, imp)
        if new_inv is None:
            status = "UNSAFE" if is_truly_unsafe() else "UNKNOWN"
            return CHCResult(
                name=prob.name,
                status=status,
                rounds=rnd,
                pos_samples=len(pos),
                neg_samples=len(neg),
                imp_samples=len(imp),
                invariant_str=_no_invariant_str(status),
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 3),
            )
        inv = new_inv

    status = "UNSAFE" if is_truly_unsafe() else "UNKNOWN"
    return CHCResult(
        name=prob.name,
        status=status,
        rounds=max_rounds,
        pos_samples=len(pos),
        neg_samples=len(neg),
        imp_samples=len(imp),
        invariant_str=_no_invariant_str(status),
        elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 3),
    )


def build_benchmark_suite() -> List[CHCProblem]:
    return [
        CHCProblem(
            name="lockstep_eq",
            domain_x=range(0, 11),
            domain_y=range(0, 11),
            init=lambda s: s == (0, 0),
            step=lambda s: [(s[0] + 1, s[1] + 1)] if s[0] < 10 and s[1] < 10 else [],
            bad=lambda s: s[0] == 10 and s[1] != 10,
        ),
        CHCProblem(
            name="sum_conservation",
            domain_x=range(0, 11),
            domain_y=range(0, 11),
            init=lambda s: s == (0, 10),
            step=lambda s: [(s[0] + 1, s[1] - 1)] if s[1] > 0 else [],
            bad=lambda s: s[0] + s[1] != 10,
        ),
        CHCProblem(
            name="bounded_gap",
            domain_x=range(0, 11),
            domain_y=range(0, 11),
            init=lambda s: s[0] == 0 and s[1] == 2,
            step=lambda s: [(s[0] + 1, s[1] + 1)] if s[0] < 8 and s[1] < 10 else [],
            bad=lambda s: s[0] > s[1],
        ),
        CHCProblem(
            name="unsafe_overflow",
            domain_x=range(0, 11),
            domain_y=range(0, 11),
            init=lambda s: s == (0, 0),
            step=lambda s: [(s[0] + 2, s[1] + 1)] if s[0] <= 8 and s[1] < 10 else [],
            bad=lambda s: s[0] == 8 and s[1] == 4,
        ),
    ]


def run_benchmarks() -> Dict[str, object]:
    results = [solve_chc_ice(p) for p in build_benchmark_suite()]
    rows = [
        {
            "name": r.name,
            "status": r.status,
            "rounds": r.rounds,
            "pos_samples": r.pos_samples,
            "neg_samples": r.neg_samples,
            "imp_samples": r.imp_samples,
            "invariant": r.invariant_str,
            "elapsed_ms": r.elapsed_ms,
        }
        for r in results
    ]
    return {"benchmarks": rows}


def main() -> None:
    res = run_benchmarks()
    out_dir = Path(__file__).parent / "charts"

    grouped_bar_chart(
        title="CHC ICE-Learning Counterexamples by Kind (+, -, ->)",
        subtitle="Samples required by Learner-Teacher loop to converge on inductive invariants",
        categories=[r["name"] for r in res["benchmarks"]],
        series=[
            ("Positive (+)", [r["pos_samples"] for r in res["benchmarks"]]),
            ("Negative (-)", [r["neg_samples"] for r in res["benchmarks"]]),
            ("Implication (->)", [r["imp_samples"] for r in res["benchmarks"]]),
        ],
        y_label="Counterexample Samples",
        out_path=out_dir / "chc_ice_samples.svg",
    )

    bar_chart(
        title="CHC Synthesis Convergence Rounds per Benchmark",
        subtitle="Total Teacher-Learner iterations until inductive proof or refutation",
        labels=[f"{r['name']} ({r['status']})" for r in res["benchmarks"]],
        values=[r["rounds"] for r in res["benchmarks"]],
        y_label="ICE Rounds",
        out_path=out_dir / "chc_convergence_rounds.svg",
    )

    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
