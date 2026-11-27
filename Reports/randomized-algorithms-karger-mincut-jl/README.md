# Randomized Algorithms: Karger-Stein Min-Cut & Johnson-Lindenstrauss Projection

> **Level:** PhD Year 1

## 1. Technical Overview

Randomization yields asymptotically faster graph algorithms and dimension-free geometric embeddings:

- **Karger & Karger-Stein Global Minimum Cut:** Repeatedly contracting uniformly random edges preserves a fixed min-cut with probability at least $\frac{2}{n(n-1)}$ because early contractions are unlikely to hit the small cut, whereas late contractions carry high risk. **Karger-Stein** branches recursively into two independent subproblems once the graph shrinks to $\lceil 1 + n/\sqrt{2} \rceil$ vertices, boosting single-trial recovery from $O(1/n^2)$ to $\Omega(1/\log n)$ in $O(n^2 \log^3 n)$ time.
- **Johnson-Lindenstrauss (JL) Random Projection:** Multiplying $N$ vectors in $\mathbb{R}^d$ by a random Rademacher matrix $A \in \{\pm 1/\sqrt{k}\}^{k \times d}$ preserves all $\binom{N}{2}$ pairwise squared Euclidean distances within $1 \pm \epsilon$ whenever $k = O(\epsilon^{-2} \log N)$ — independent of the ambient dimension $d$.

```mermaid
flowchart LR
    G["Graph G (Two K_8 Cliques + 3 Bridges)"] --> K["Plain Karger Contraction -> 25.0% Hit Rate"]
    G --> KS["Karger-Stein Recursive Branch at n/sqrt(2) -> 98.3% Hit Rate"]
    Pts["40 Points in R^160 (780 Pairs)"] --> JL["Rademacher Projection A in {+/-1/sqrt(k)}^{k x d}"]
    JL --> Dist["Pairwise Distortion Decays O(1/sqrt(k))"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/randomized-algorithms-karger-mincut-jl/poc.py
python3 -W error -m unittest discover -s Reports/randomized-algorithms-karger-mincut-jl -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Karger vs. Karger-Stein Single-Trial Min-Cut Recovery (Two $K_8$ Cliques, Min-Cut = 3, 60 Trials)

| Algorithm | Exact Min-Cut Recovery Rate (%) |
| :--- | ---: |
| **Plain Karger (Single Trial)** | 25.0% |
| **Karger-Stein (Recursive Branching)** | **98.3%** |

### 3.2 Johnson-Lindenstrauss Distortion ($\mathbb{R}^{160} \to \mathbb{R}^k$, 780 Pairs)

| Target Dimension `k` | Mean Squared-Distance Distortion | Max Pairwise Distortion |
| :--- | ---: | ---: |
| `k = 10` | 0.3687 | 1.6125 |
| `k = 20` | 0.2449 | 1.0559 |
| `k = 40` | 0.2187 | 1.0255 |
| `k = 80` | 0.1170 | **0.5000** |
| `k = 120` | **0.0975** | 0.5153 |

![Karger vs Karger-Stein](charts/karger_vs_karger_stein.svg)

![JL Projection Distortion](charts/jl_projection_distortion.svg)
