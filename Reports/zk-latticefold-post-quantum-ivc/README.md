# LatticeFold: Post-Quantum Lattice-Based Folding & IVC

> **Level:** PhD Year 5

## 1. Technical Overview

Elliptic-curve folding schemes (Nova, HyperNova) rely on discrete-logarithm hardness and are broken by Shor's algorithm. **LatticeFold** achieves post-quantum Incrementally Verifiable Computation (IVC) over cyclotomic rings $R_q = \mathbb{Z}_q[X]/(X^d+1)$ backed by **Module-SIS** hardness:

- **Ajtai Linear Ring Commitments:** Commits to a low-norm witness vector $w \in R_q^m$ via $C = A \cdot w \pmod q$. Binding holds if and only if the witness $\ell_\infty$ norm remains below the Module-SIS threshold $\beta_{\text{SIS}}$.
- **Witness Norm Explosion in Naive Folding:** Repeatedly folding instances $w_{\text{new}} = w_{\text{acc}} + c \cdot w_{\text{fresh}}$ causes $\|w\|_{\infty}$ to accumulate across IVC steps, eventually breaching $\beta_{\text{SIS}}$ and destroying commitment binding.
- **Gadget Base-$b$ Decomposition:** Before each fold, LatticeFold decomposes the running witness into $L$ low-norm limbs $w = \sum_{k=0}^{L-1} b^k w^{(k)}$ ($\|w^{(k)}\|_\infty \le b/2$), verifies linear commitment recombination $\sum b^k C^{(k)} = C$, and folds the low-norm limbs with sparse ternary Fiat-Shamir challenges—keeping $\|w\|_{\infty}$ strictly bounded across arbitrary IVC depths.

```mermaid
flowchart LR
    W["Running Witness w (||w||_inf <= beta)"] --> GD["Balanced Base-b Gadget Decomposition"]
    GD --> L["L Low-Norm Limbs w^(0)..w^(L-1)"]
    L --> RC["Verifier Checks sum b^k C^(k) == C"]
    RC --> F["Fold Limbs + Fresh Witness w_fresh via Sparse Ternary c_k"]
    F --> W2["Bounded Folded Witness (||w'||_inf <= beta_SIS)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/zk-latticefold-post-quantum-ivc/poc.py
python3 -W error -m unittest discover -s Reports/zk-latticefold-post-quantum-ivc -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Witness $\ell_\infty$ Norm Across 10 IVC Steps ($d=16, q=65537, \beta_{\text{SIS}}=64$)

| IVC Step | Naive Folding $\|w\|_\infty$ | LatticeFold $\|w\|_\infty$ | Module-SIS Limit ($\beta_{\text{SIS}}$) |
| :--- | ---: | ---: | ---: |
| `Step 1` | 3 | **5** | 64 |
| `Step 3` | 9 | **7** | 64 |
| `Step 5` | 12 | **7** | 64 |
| `Step 7` | 11 | **8** | 64 |
| `Step 10` | 10 | **6** | 64 |

- **Average LatticeFold Step Latency:** `0.358 ms` per folding step (including Ajtai commitment, limb recombination verification, and opening check).

### 3.2 Gadget Decomposition Base Tradeoff (5 IVC Steps)

| Base ($b$) | Limbs ($L$) | Peak Folded $\|w\|_\infty$ | 5-Step Total Time (ms) |
| :--- | ---: | ---: | ---: |
| `b = 2` | 5 | **6** | `2.967` |
| `b = 4` | 3 | **9** | `2.263` |
| `b = 8` | 2 | **13** | `2.122` |

![Norm Growth Comparison](charts/norm_growth_comparison.svg)

![Gadget Base Tradeoff](charts/gadget_base_tradeoff.svg)
