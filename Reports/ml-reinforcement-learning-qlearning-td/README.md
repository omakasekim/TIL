# Reinforcement Learning: SARSA, Q-Learning & Expected SARSA

> **Level:** Master's Year 1

## 1. Technical Overview

The 4×12 Cliff-Walking GridWorld MDP cleanly separates **on-policy** from **off-policy** Temporal-Difference (TD(0)) control under `ε`-greedy exploration (`ε = 0.1`, `α = 0.5`, `γ = 1.0`):

- **Q-Learning (Off-Policy TD):** Bootstraps using `max_a Q(s', a)`, converging to the optimal greedy 13-step path (`return = -13.0`) hugging the cliff edge. However, during online `ε`-greedy exploration, occasional random steps plunge off the cliff (`-100` penalty), hurting online performance.
- **SARSA (On-Policy TD):** Bootstraps using the actual next `ε`-greedy action `Q(s', a')`, internalizing exploration risk and learning a safer upper path away from the cliff.
- **Expected SARSA:** Replaces the noisy single-sample next action with the exact policy expectation `E_π[Q(s', a)]`, eliminating update variance and achieving the best steady-state online return.

```mermaid
flowchart LR
    State["GridWorld State (r, c)"] --> Policy["ε-Greedy Action Selection"]
    Policy --> Env["Cliff-Walking Env (-1 step, -100 cliff)"]
    Env --> TD{"TD(0) Target"}
    TD -->|"Q-Learning"| MaxQ["r + γ max_a Q(s', a)"]
    TD -->|"SARSA"| OnQ["r + γ Q(s', a')"]
    TD -->|"Expected SARSA"| ExpQ["r + γ Σ π(a|s') Q(s', a)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/ml-reinforcement-learning-qlearning-td/poc.py
python3 -W error -m unittest discover -s Reports/ml-reinforcement-learning-qlearning-td -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Steady-State Online Return vs. Greedy Evaluation (10-Seed Mean, 400 Episodes)

| Algorithm | Late Online Return (Ep 250–400) | Late Online Penalty | Greedy Eval Return |
| :--- | ---: | ---: | ---: |
| SARSA (On-Policy) | -26.55 | 26.55 | -17.20 |
| Q-Learning (Off-Policy) | -48.35 | 48.35 | **-13.00** |
| **Expected SARSA** | **-21.23** | **21.23** | -15.00 |

![RL Learning Curves](charts/rl_learning_curves.svg)

![RL Online Penalty](charts/rl_online_penalty.svg)
