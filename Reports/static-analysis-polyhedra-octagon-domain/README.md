# Static Analysis: Interval Domain vs. Octagon Domain (DBM) Abstract Interpretation

> **Level:** PhD Year 1

## 1. Technical Overview

Abstract interpretation proves program safety properties statically without executing all concrete paths. The choice of abstract domain governs the tradeoff between **relational precision** and **computational complexity**:

- **Non-Relational Interval Domain ($O(n)$):** Tracks independent bounds $[l_i, u_i]$ per variable. Even with Cousot-Cousot widening and narrowing, intervals lose all coupling between variables (e.g., `i == j` or `i + j == 20`), triggering false alarms on relational array-bound checks.
- **Relational Octagon Domain (Miné 2006, $O(n^3)$):** Encodes all constraints of the form $\pm x_i \pm x_j \le c$ in a $2n \times 2n$ **Difference Bound Matrix (DBM)** over signed variables $\{+x_i, -x_i\}$. Floyd-Warshall shortest-path closure plus tightening propagates transitive invariants across variables so narrowing `i <= 10` automatically deduces `j <= 10` through `j - i <= 0`.

```mermaid
flowchart LR
    Loop["Program Loop (i++, j++ / i++, j--)"] --> IV["Interval Domain O(n): Widening + Narrowing"]
    Loop --> OC["Octagon DBM 2n x 2n: Widening + Narrowing"]
    OC --> FW["Floyd-Warshall Closure + Tightening O(n^3)"]
    IV -->|"Proves 1/5"| R1["Misses Relational Array & Conservation Bounds"]
    FW -->|"Proves 5/5"| R2["Proves i == j, j <= 10, i + j <= 20, j >= 0"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/static-analysis-polyhedra-octagon-domain/poc.py
python3 -W error -m unittest discover -s Reports/static-analysis-polyhedra-octagon-domain -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Relational Safety Verification Suite

| Safety Invariant | Interval Domain | Octagon Domain (DBM) |
| :--- | :---: | :---: |
| `lockstep_diff_i_eq_j` (`i - j == 0`) | Failed | **Proved** |
| `lockstep_array_bound_j_le_10` (`j <= 10`) | Failed | **Proved** |
| `conservation_i_plus_j_le_20` (`i + j <= 20`) | Failed | **Proved** |
| `conservation_j_ge_0` (`j >= 0`) | Failed | **Proved** |
| `unary_loop_bound_i_le_10` (`i <= 10`) | **Proved** | **Proved** |
| **Total Proved** | **1 / 5** | **5 / 5** |

### 3.2 Abstract Domain Transfer Cost Scaling

| Variables `n` | Interval Ops `O(n)` | Octagon DBM Closure Ops `O((2n)^3)` |
| :--- | ---: | ---: |
| `n = 2` | 4 | 64 |
| `n = 4` | 8 | 512 |
| `n = 6` | 12 | 1,728 |
| `n = 8` | 16 | 4,096 |
| `n = 10` | 20 | 8,000 |

Ops are counted on a fully constrained DBM, where closure costs exactly $(2n)^3$ relaxations. Rows with no constraint are skipped, so a sparse DBM costs less.

![Domain Precision Proved](charts/domain_precision_proved.svg)

![Octagon Closure Scaling](charts/octagon_closure_scaling.svg)
