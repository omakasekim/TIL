# Probabilistic Model Checking for Discrete-Time Markov Chains (DTMCs)

> **Level:** PhD Year 3

## 1. Technical Overview

Probabilistic Model Checking verifies quantitative specifications expressed in **PCTL (Probabilistic Computation Tree Logic)** over Discrete-Time Markov Chains (DTMCs) $(S, P, R)$:

- **Exact Unbounded Reachability $P_s(\Diamond T)$:** Partitions states into $S_{\text{yes}} = T$, $S_{\text{no}}$ (cannot reach $T$ via reverse BFS), and $S_?$, then solves the exact linear system $(I - P_?) x = b$ via Gaussian elimination (or iteratively via Jacobi / Gauss-Seidel Value Iteration).
- **Step-Bounded Reachability $P_s(\Diamond^{\le k} T)$:** Computes exact $k$-step matrix-vector recurrence $x^{(k)} = P \cdot x^{(k-1)}$ with $x^{(k)}[t] = 1$ for $t \in T$.
- **Expected Cumulative Reward $E_s[\Diamond A]$:** Solves $(I - P_?) r = c$ to compute exact expected steps/transmissions before absorption. States that can miss $A$ with positive probability get the value $\infty$, as PCTL defines it.

```mermaid
flowchart LR
    DTMC["DTMC (S, P, Rewards)"] --> BFS["Reverse BFS: Partition S_yes, S_no, S_?"]
    BFS --> LIN["Linear System (I - P_?) x = b (Exact / Gauss-Seidel)"]
    LIN --> PCTL["Verify PCTL Reachability & Expected Rewards"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/verification-probabilistic-model-checking-dtmc/poc.py
python3 -W error -m unittest discover -s Reports/verification-probabilistic-model-checking-dtmc -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Knuth-Yao 6-Sided Die from Fair Coin (13-State DTMC)

- **Exact Face Probabilities:** Every face $1 \dots 6$ verified at **`0.166667`** (exact $1/6$).
- **Exact Expected Coin Flips:** **`3.666667`** (exact $11/3$).
- **Iterative Solver Convergence ($\text{tol} = 10^{-9}$):** Gauss-Seidel converged in **`17` iterations** vs. **`30` iterations** for Jacobi (**1.76x** faster).

### 3.2 Bounded Retransmission Protocol ($K = 4$ Retries) Delivery Reliability

| Channel Loss Rate ($p_{\text{loss}}$) | Exact Delivery Prob $P(\Diamond \text{Delivered})$ | Expected Transmissions $E[\text{tx}]$ |
| :--- | ---: | ---: |
| `5%` | **100.000%** | `1.053` |
| `15%` | **99.992%** | `1.176` |
| `25%` | **99.902%** | `1.332` |
| `40%` | **98.976%** | `1.650` |
| `55%` | **94.967%** | `2.110` |

![Knuth-Yao Bounded Reachability](charts/knuth_yao_bounded_reach.svg)

![BRP Delivery Reliability](charts/brp_delivery_reliability.svg)
