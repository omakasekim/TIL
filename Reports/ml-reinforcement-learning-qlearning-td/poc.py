#!/usr/bin/env python3
"""Masters-Y1 Module 18: Reinforcement Learning — SARSA, Q-Learning & Expected SARSA.

Implements the canonical 4x12 Cliff-Walking GridWorld MDP and compares three
model-free Temporal-Difference (TD) control algorithms:
1. SARSA (On-Policy TD(0)): updates toward the actual next epsilon-greedy action,
   learning the safer upper trajectory away from the -100 cliff.
2. Q-Learning (Off-Policy TD(0)): updates toward max_a Q(s', a), learning the
   optimal shortest cliff-edge path (higher greedy return, lower online return).
3. Expected SARSA: updates toward E_pi[Q(s', a)], reducing update variance while
   achieving superior online return.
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

from scripts.svg_charts import bar_chart, line_chart

ROWS, COLS = 4, 12
START = (3, 0)
GOAL = (3, 11)
ACTIONS = ((-1, 0), (1, 0), (0, -1), (0, 1))  # Up, Down, Left, Right


def step_env(state: Tuple[int, int], action: int) -> Tuple[Tuple[int, int], float, bool]:
    dr, dc = ACTIONS[action]
    nr = max(0, min(ROWS - 1, state[0] + dr))
    nc = max(0, min(COLS - 1, state[1] + dc))
    nxt = (nr, nc)
    if nr == 3 and 1 <= nc <= 10:
        return START, -100.0, False
    if nxt == GOAL:
        return nxt, -1.0, True
    return nxt, -1.0, False


def choose_eps_greedy(q_vals: List[float], eps: float, rng: random.Random) -> int:
    if rng.random() < eps:
        return rng.randrange(len(q_vals))
    best = max(q_vals)
    best_idxs = [i for i, v in enumerate(q_vals) if v == best]
    return rng.choice(best_idxs)


def train_td(
    algo: str,
    episodes: int = 400,
    alpha: float = 0.5,
    gamma: float = 1.0,
    eps: float = 0.1,
    seed: int = 42,
) -> Tuple[List[float], Dict[Tuple[int, int], List[float]]]:
    rng = random.Random(seed)
    q: Dict[Tuple[int, int], List[float]] = {
        (r, c): [0.0, 0.0, 0.0, 0.0] for r in range(ROWS) for c in range(COLS)
    }
    returns: List[float] = []

    for _ in range(episodes):
        s = START
        a = choose_eps_greedy(q[s], eps, rng)
        ep_ret = 0.0
        for _step in range(200):
            ns, reward, done = step_env(s, a)
            ep_ret += reward
            if done:
                target = reward
                q[s][a] += alpha * (target - q[s][a])
                break

            na = choose_eps_greedy(q[ns], eps, rng)
            if algo == "sarsa":
                bootstrap = q[ns][na]
            elif algo == "q_learning":
                bootstrap = max(q[ns])
            elif algo == "expected_sarsa":
                best_v = max(q[ns])
                best_cnt = sum(1 for v in q[ns] if v == best_v)
                exp_v = 0.0
                for v in q[ns]:
                    p = eps / 4.0 + ((1.0 - eps) / best_cnt if v == best_v else 0.0)
                    exp_v += p * v
                bootstrap = exp_v
            else:
                raise ValueError(f"Unknown algo: {algo}")

            q[s][a] += alpha * (reward + gamma * bootstrap - q[s][a])
            s, a = ns, na
        returns.append(ep_ret)
    return returns, q


def eval_greedy_policy(q: Dict[Tuple[int, int], List[float]]) -> float:
    s = START
    total = 0.0
    for _ in range(100):
        best_v = max(q[s])
        a = q[s].index(best_v)
        ns, r, done = step_env(s, a)
        total += r
        s = ns
        if done:
            break
    return total


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    algos = ("sarsa", "q_learning", "expected_sarsa")
    # Average over 10 seeds for smooth, low-variance curves
    seeds = list(range(10))
    episodes = 400
    avg_curves: Dict[str, List[float]] = {}
    summary: Dict[str, Dict[str, float]] = {}

    for algo in algos:
        all_rets = []
        greedy_rets = []
        for sd in seeds:
            rets, q = train_td(algo, episodes=episodes, alpha=0.5, eps=0.1, seed=sd)
            all_rets.append(rets)
            greedy_rets.append(eval_greedy_policy(q))

        # Bin into 8 blocks of 50 episodes; plot positive cost (|return|) or shifted score
        bins = []
        for b in range(0, episodes, 50):
            vals = [r[t] for r in all_rets for t in range(b, b + 50)]
            bins.append(round(-sum(vals) / len(vals), 2))  # Avg penalty magnitude (lower is better)
        avg_curves[algo] = bins
        late_online = round(sum(r[t] for r in all_rets for t in range(250, episodes)) / (len(seeds) * 150), 2)
        summary[algo] = {
            "late_online_return": late_online,
            "late_online_penalty": round(-late_online, 2),
            "greedy_eval_return": round(sum(greedy_rets) / len(greedy_rets), 2),
        }

    line_chart(
        title="Cliff-Walking Online Penalty Magnitude (10-Seed Mean, Lower = Safer)",
        subtitle="On-policy SARSA & Expected SARSA avoid cliff falls; Q-Learning hugs the cliff edge",
        x_labels=[f"Ep {b + 50}" for b in range(0, episodes, 50)],
        series=[
            ("SARSA Penalty", avg_curves["sarsa"]),
            ("Q-Learning Penalty", avg_curves["q_learning"]),
            ("Expected SARSA Penalty", avg_curves["expected_sarsa"]),
        ],
        y_label="Avg Episode Penalty (|Return|)",
        out_path=out_dir / "rl_learning_curves.svg",
    )

    bar_chart(
        title="Steady-State Online Penalty (Episodes 250-400, Lower = Better)",
        subtitle="Expected SARSA achieves lowest online penalty; Q-Learning incurs cliff-fall variance",
        labels=["SARSA (On-Policy)", "Q-Learning (Off-Policy)", "Expected SARSA"],
        values=[
            summary["sarsa"]["late_online_penalty"],
            summary["q_learning"]["late_online_penalty"],
            summary["expected_sarsa"]["late_online_penalty"],
        ],
        y_label="Mean Episode Penalty",
        out_path=out_dir / "rl_online_penalty.svg",
        colors=["#38bdf8", "#f43f5e", "#34d399"],
    )

    return {"cliff_walking_summary": summary, "binned_penalties": avg_curves}


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
