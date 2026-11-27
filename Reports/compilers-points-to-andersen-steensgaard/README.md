# Points-To Analysis: Andersen's vs. Steensgaard's Algorithm

> **Level:** Master's Year 1

## 1. Technical Overview

Static pointer (alias) analysis computes a sound over-approximation of the heap/stack objects each pointer variable may reference (`pts(p)`), enabling compiler optimizations, devirtualization, and memory-safety verification:

- **Andersen's Inclusion-Based Analysis (`O(N^3)` worst case):** Models assignments `p = q` as directed subset constraints `pts(q) ⊆ pts(p)` and resolves indirect `LOAD` (`p = *q`) and `STORE` (`*p = q`) constraints via a worklist fixed-point solver. Preserves directional flow precision.
- **Steensgaard's Unification-Based Analysis (`O(N α(N))` almost linear):** Models assignments as bidirectional equality constraints `pts(p) = pts(q)` using a union-find disjoint-set structure. Trades precision (merging unrelated points-to sets through fan-in hub variables) for near-linear scalability.

```mermaid
flowchart LR
    IR["Pointer IR (ALLOC, COPY, LOAD, STORE)"] --> And["Andersen Worklist Solver (pts(q) ⊆ pts(p))"]
    IR --> Ste["Steensgaard Union-Find (pts(p) = pts(q))"]
    And -->|"Tighter Precision"| Res1["Smaller |pts(v)|, Fewer False Aliases"]
    Ste -->|"Near-Linear O(N α(N))"| Res2["Sound Superset of Andersen"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/compilers-points-to-andersen-steensgaard/poc.py
python3 -W error -m unittest discover -s Reports/compilers-points-to-andersen-steensgaard -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Precision vs. Solver Cost Across Pointer IR Sizes

| Program Size | Andersen Avg `|pts(v)|` | Steensgaard Avg `|pts(v)|` | Andersen Ops | Steensgaard Ops |
| :--- | ---: | ---: | ---: | ---: |
| 20 Vars | **1.65** | 6.95 | 114 | 301 |
| 40 Vars | **3.30** | 11.80 | 506 | 610 |
| 80 Vars | **4.26** | 24.10 | 1,005 | 1,208 |
| 120 Vars | **4.96** | 40.95 | 2,241 | **1,831** |

![Points-To Precision](charts/points_to_precision.svg)

![Points-To Solver Cost](charts/points_to_cost.svg)
