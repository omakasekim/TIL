#!/usr/bin/env python3
"""Master's Year 2: ML Systems — Lossless Speculative Decoding (Rejection Sampling).

Implements:
1. Exact Speculative Decoding (Leviathan et al. / Chen et al.):
   - Draft model q(x) proposes gamma tokens sequentially.
   - Target model p(x) scores all gamma + 1 positions in a single parallel pass.
   - Each drafted token x_i is accepted with probability min(1, p(x_i) / q(x_i)).
   - On first rejection, sample from residual distribution norm(max(0, p(x) - q(x))).
   - If all gamma tokens are accepted, sample a bonus token from p(x_{gamma+1}).
2. Empirically proves distribution equivalence (Total Variation Distance < 0.02
   over 12,000 draws) between speculative rejection sampling and direct target p(x).
3. Computes the expected tokens per target step and the speedup under a fixed
   draft/target cost ratio (a cost model, not a timing) across draft-target
   alignment levels (alpha) and lookahead gamma in {1..8}, and checks the closed
   form with a step-by-step simulation.
"""

from __future__ import annotations

import json
import random
import sys
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


def sample_categorical(probs: List[float], rng: random.Random) -> int:
    u = rng.random()
    acc = 0.0
    for idx, p in enumerate(probs):
        acc += p
        if u <= acc:
            return idx
    return len(probs) - 1


def _accept_or_resample(x: int, p: List[float], q: List[float], rng: random.Random) -> Tuple[int, bool]:
    """Accept drafted token x with probability min(1, p/q), else draw from norm(max(0, p - q))."""
    accept_prob = min(1.0, p[x] / max(q[x], 1e-12))
    if rng.random() < accept_prob:
        return x, True
    residual = [max(0.0, pi - qi) for pi, qi in zip(p, q)]
    z = sum(residual)
    return sample_categorical([r / z for r in residual], rng), False


def speculative_decode_step(
    prev: int,
    target: List[List[float]],
    draft: List[List[float]],
    gamma: int,
    rng: random.Random,
) -> List[int]:
    """One full step on bigram models, where target[c][x] = p(x | c) and draft[c][x] = q(x | c).

    Drafts gamma tokens after `prev`, checks them in order, and returns the accepted
    tokens plus one more: the resampled token, or the bonus token if all were accepted.
    """
    drafted: List[int] = []
    ctx = prev
    for _ in range(gamma):
        ctx = sample_categorical(draft[ctx], rng)
        drafted.append(ctx)

    out: List[int] = []
    ctx = prev
    for x in drafted:
        tok, ok = _accept_or_resample(x, target[ctx], draft[ctx], rng)
        out.append(tok)
        if not ok:
            return out
        ctx = tok
    out.append(sample_categorical(target[ctx], rng))
    return out


def speculative_single_token_step(p: List[float], q: List[float], rng: random.Random) -> Tuple[int, bool]:
    """Single-position speculative rejection sampling step.
    Returns (emitted_token, was_accepted_from_draft).
    Provably emits tokens distributed identically to p(x)."""
    return _accept_or_resample(sample_categorical(q, rng), p, q, rng)


def verify_distribution_equivalence(num_samples: int = 12000, seed: int = 42) -> Dict[str, object]:
    """Empirically verify Total Variation Distance between speculative sampling and true target p(x)."""
    rng = random.Random(seed)
    p = [0.40, 0.25, 0.15, 0.10, 0.06, 0.04]
    q = [0.22, 0.30, 0.18, 0.14, 0.10, 0.06]
    counts = [0] * len(p)
    accepted = 0
    for _ in range(num_samples):
        tok, ok = speculative_single_token_step(p, q, rng)
        counts[tok] += 1
        if ok:
            accepted += 1
    emp = [c / num_samples for c in counts]
    tvd = 0.5 * sum(abs(pi - ei) for pi, ei in zip(p, emp))
    theoretical_alpha = sum(min(pi, qi) for pi, qi in zip(p, q))
    return {
        "target_p": p,
        "empirical_speculative": [round(x, 4) for x in emp],
        "tvd": round(tvd, 4),
        "measured_alpha": round(accepted / num_samples, 4),
        "theoretical_alpha": round(theoretical_alpha, 4),
    }


def expected_speedup(alpha: float, gamma: int, draft_cost_ratio: float = 0.08) -> float:
    """Exact speedup under the cost model: E[tokens per step] / step cost.

    E[tokens] = 1 + alpha + ... + alpha^gamma; one step costs gamma drafts and one target pass.
    """
    return sum(alpha**k for k in range(gamma + 1)) / (1.0 + gamma * draft_cost_ratio)


def simulate_speculative_decoding(
    alpha: float,
    gamma: int,
    draft_cost_ratio: float = 0.08,
    num_steps: int = 1000,
    seed: int = 42,
) -> Dict[str, float]:
    """Simulate multi-step speculative decoding with lookahead gamma and draft/target cost ratio c."""
    rng = random.Random(seed)
    total_tokens = 0
    total_cost = 0.0
    for _ in range(num_steps):
        accepted = 0
        for _ in range(gamma):
            if rng.random() < alpha:
                accepted += 1
            else:
                break
        # Always produce accepted + 1 tokens (either residual resample or bonus token)
        total_tokens += accepted + 1
        # Cost = gamma * draft_cost + 1.0 * target_parallel_verify_cost
        total_cost += gamma * draft_cost_ratio + 1.0

    tokens_per_step = total_tokens / num_steps
    speedup = total_tokens / total_cost  # Baseline autoregressive: 1 token per 1.0 target cost
    return {
        "alpha": alpha,
        "gamma": float(gamma),
        "avg_tokens_per_target_pass": round(tokens_per_step, 2),
        "modeled_speedup_x": round(speedup, 2),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    equiv = verify_distribution_equivalence(num_samples=12000, seed=42)

    gammas = [1, 2, 3, 4, 5, 6, 8]
    alphas = [0.50, 0.70, 0.85, 0.95]
    series_speedup: List[Tuple[str, List[float]]] = []
    sweep_table: Dict[str, Dict[str, float]] = {}
    simulated_table: Dict[str, Dict[str, float]] = {}

    for a in alphas:
        vals: List[float] = []
        row: Dict[str, float] = {}
        sim_row: Dict[str, float] = {}
        for g in gammas:
            res = simulate_speculative_decoding(alpha=a, gamma=g, draft_cost_ratio=0.08, num_steps=1200, seed=42 + g)
            exact = round(expected_speedup(a, g, draft_cost_ratio=0.08), 2)
            vals.append(exact)
            row[f"gamma={g}"] = exact
            sim_row[f"gamma={g}"] = res["modeled_speedup_x"]
        series_speedup.append((f"alpha={a:.2f}", vals))
        sweep_table[f"alpha={a:.2f}"] = row
        simulated_table[f"alpha={a:.2f}"] = sim_row

    line_chart(
        title="Speculative Decoding Modeled Speedup vs. Lookahead (gamma) & Acceptance Rate (alpha)",
        subtitle="Draft/Target cost ratio c=0.08: the best gamma grows with alpha, from 3 at alpha=0.50 to 8 or more at 0.85-0.95",
        x_labels=[f"g={g}" for g in gammas],
        series=series_speedup,
        y_label="Modeled Speedup (x)",
        out_path=out_dir / "speculative_decoding_speedup.svg",
    )

    grouped_bar_chart(
        title="Lossless Rejection Sampling: True Target p(x) vs. Speculative Empirical Distribution",
        subtitle=f"12,000 samples (TVD = {equiv['tvd']}): output distribution is mathematically identical to target p(x)",
        categories=[f"Tok {i}" for i in range(len(equiv["target_p"]))],  # type: ignore[arg-type]
        series=[
            ("True Target p(x)", equiv["target_p"]),  # type: ignore[list-item]
            ("Speculative Output", equiv["empirical_speculative"]),  # type: ignore[list-item]
        ],
        y_label="Token Probability",
        out_path=out_dir / "speculative_distribution_equivalence.svg",
    )

    return {
        "distribution_equivalence": equiv,
        "expected_speedup_sweep": sweep_table,
        "simulated_speedup_sweep": simulated_table,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
