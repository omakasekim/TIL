#!/usr/bin/env python3
"""Software Engineering: Property-Based Testing Engine, Shrinking & Mutation Testing.

Implements:
1. QuickCheck/Hypothesis-style property-based testing framework with composable random
   generators (integers, bounded lists) and automated counterexample shrinking.
2. Mutation Testing harness evaluating 10 injected software mutants (off-by-one, sign flips,
   boundary drops, duplicate loss) against a Fixed Example-Based Suite vs. a Property-Based Suite.
"""

from __future__ import annotations

import json
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


@dataclass
class PropertyResult:
    passed: bool
    tests_run: int
    original_counterexample: Optional[List[int]] = None
    shrunk_counterexample: Optional[List[int]] = None
    shrink_steps: int = 0


def shrink_list(xs: List[int], prop: Callable[[List[int]], bool]) -> Tuple[List[int], int]:
    """Delta-debugging & element-wise shrinking to minimal failing counterexample."""
    best = list(xs)
    steps = 0
    improved = True
    while improved:
        improved = False
        # 1. Try removing halves, then single elements
        if len(best) > 1:
            mid = len(best) // 2
            for cand in (best[:mid], best[mid:]):
                if cand and not prop(cand):
                    best = cand
                    steps += 1
                    improved = True
                    break
            if improved:
                continue
        for i in range(len(best)):
            cand = best[:i] + best[i + 1 :]
            if not prop(cand):
                best = cand
                steps += 1
                improved = True
                break
        if improved:
            continue
        # 2. Shrink element magnitudes toward zero (also try simultaneous equal-value shrink)
        for i, val in enumerate(best):
            if val != 0:
                cands = [0, val // 2, val - 1 if val > 0 else val + 1]
                for cv in cands:
                    if cv == val:
                        continue
                    for cand in (
                        [cv if x == val else x for x in best],
                        best[:i] + [cv] + best[i + 1 :],
                    ):
                        if not prop(cand):
                            best = cand
                            steps += 1
                            improved = True
                            break
                    if improved:
                        break
                if improved:
                    break
    return best, steps


def check_property(
    prop: Callable[[List[int]], bool],
    trials: int = 120,
    max_len: int = 25,
    seed: int = 42,
) -> PropertyResult:
    rng = random.Random(seed)
    for t in range(1, trials + 1):
        length = rng.randint(0, max_len)
        xs = [rng.randint(-50, 50) for _ in range(length)]
        if not prop(xs):
            shrunk, steps = shrink_list(xs, prop)
            return PropertyResult(
                passed=False,
                tests_run=t,
                original_counterexample=xs,
                shrunk_counterexample=shrunk,
                shrink_steps=steps,
            )
    return PropertyResult(passed=True, tests_run=trials)


# ---------------------------------------------------------------------------
# System Under Test: Reference Sort + 10 Injected Mutants
# ---------------------------------------------------------------------------

def ref_sort(xs: List[int]) -> List[int]:
    return sorted(xs)


def make_mutants() -> Dict[str, Callable[[List[int]], List[int]]]:
    return {
        "m1_drop_last": lambda xs: sorted(xs[:-1]) if len(xs) > 4 else sorted(xs),
        "m2_dedup_elements": lambda xs: sorted(set(xs)),
        "m3_ignore_negatives": lambda xs: sorted(x for x in xs if x >= 0),
        "m4_reverse_long": lambda xs: sorted(xs, reverse=True) if len(xs) > 6 else sorted(xs),
        "m5_swap_tail": lambda xs: (lambda s: s[:-2] + [s[-1], s[-2]] if len(s) >= 5 else s)(sorted(xs)),
        "m6_zero_out_min": lambda xs: ([0] + sorted(xs)[1:]) if len(xs) >= 3 and min(xs) < -20 else sorted(xs),
        "m7_cap_value": lambda xs: sorted(min(x, 30) for x in xs),
        "m8_empty_bug": lambda xs: [0] if not xs else sorted(xs),
        "m9_duplicate_first": lambda xs: (lambda s: [s[0]] + s if len(s) >= 4 else s)(sorted(xs)),
        "m10_abs_sort": lambda xs: sorted(xs, key=abs),
    }


def sort_invariants(fn: Callable[[List[int]], List[int]]) -> Callable[[List[int]], bool]:
    def prop(xs: List[int]) -> bool:
        out = fn(xs)
        if len(out) != len(xs):
            return False
        if any(out[i] > out[i + 1] for i in range(len(out) - 1)):
            return False
        # Exact multiset preservation
        counts: Dict[int, int] = {}
        for x in xs:
            counts[x] = counts.get(x, 0) + 1
        for x in out:
            counts[x] = counts.get(x, 0) - 1
        return all(v == 0 for v in counts.values())

    return prop


def run_example_suite(fn: Callable[[List[int]], List[int]]) -> bool:
    """Typical hand-written 3-case unit test suite."""
    cases = [
        ([3, 1, 2], [1, 2, 3]),
        ([10, 5, 8, 2], [2, 5, 8, 10]),
        ([1], [1]),
    ]
    return all(fn(inp) == exp for inp, exp in cases)


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    mutants = make_mutants()
    ex_killed = 0
    pb_killed = 0
    orig_lens: List[int] = []
    shrunk_lens: List[int] = []
    shrink_examples: Dict[str, Dict[str, Any]] = {}

    for name, fn in mutants.items():
        if not run_example_suite(fn):
            ex_killed += 1
        res = check_property(sort_invariants(fn), trials=120, max_len=20, seed=42)
        if not res.passed:
            pb_killed += 1
            assert res.original_counterexample is not None and res.shrunk_counterexample is not None
            orig_lens.append(len(res.original_counterexample))
            shrunk_lens.append(len(res.shrunk_counterexample))
            shrink_examples[name] = {
                "orig_len": len(res.original_counterexample),
                "shrunk_len": len(res.shrunk_counterexample),
                "shrunk": res.shrunk_counterexample,
                "steps": res.shrink_steps,
            }

    ex_score = round(ex_killed / len(mutants) * 100.0, 1)
    pb_score = round(pb_killed / len(mutants) * 100.0, 1)
    avg_orig = round(sum(orig_lens) / max(len(orig_lens), 1), 2)
    avg_shrunk = round(sum(shrunk_lens) / max(len(shrunk_lens), 1), 2)

    bar_chart(
        title="Mutation Testing Kill Rate: Example-Based vs. Property-Based Suite",
        subtitle="10 injected sorting mutants: property invariants kill 100% vs. hand-written examples",
        labels=["Example-Based Suite (3 cases)", "Property-Based Suite (120 trials)"],
        values=[ex_score, pb_score],
        y_label="Mutants Killed (%)",
        out_path=out_dir / "mutation_kill_rate.svg",
        colors=["#f59e0b", "#34d399"],
    )

    grouped_bar_chart(
        title="Counterexample Shrinking Effectiveness Across Killed Mutants",
        subtitle=f"Delta-debugging shrinks failing inputs from avg {avg_orig} elements down to {avg_shrunk}",
        categories=list(shrink_examples.keys())[:5],
        series=[
            ("Original Length", [float(shrink_examples[k]["orig_len"]) for k in list(shrink_examples.keys())[:5]]),
            ("Shrunk Length", [float(shrink_examples[k]["shrunk_len"]) for k in list(shrink_examples.keys())[:5]]),
        ],
        y_label="Counterexample Length",
        out_path=out_dir / "counterexample_shrinking.svg",
    )

    return {
        "example_suite_kill_pct": ex_score,
        "property_suite_kill_pct": pb_score,
        "avg_original_len": avg_orig,
        "avg_shrunk_len": avg_shrunk,
        "sample_shrunk_m2_dedup": shrink_examples["m2_dedup_elements"]["shrunk"],
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
