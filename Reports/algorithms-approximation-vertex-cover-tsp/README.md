# Approximation Algorithms: Vertex Cover & Metric TSP

> **Level:** Master's Year 1

## 1. Technical Overview

For NP-hard optimization problems, polynomial-time approximation algorithms deliver provable worst-case ratios against the exact optimum `OPT`:

- **Minimum Vertex Cover:**
  - **2-Approximation Maximal Matching:** Repeatedly selects an uncovered edge `(u, v)` and adds *both* endpoints. Since any valid cover must contain at least one endpoint of each disjoint matched edge, `|ALG| ≤ 2 · OPT`.
  - **High-Degree Greedy:** Iteratively picks the highest-degree uncovered vertex (`O(log n)` worst case, often `1.0x` on random graphs).
- **Metric Traveling Salesperson Problem (Euclidean TSP):**
  - **MST Double-Tree 2-Approximation:** Constructs a Minimum Spanning Tree (`w(MST) ≤ OPT`) and shortcuts its DFS preorder walk via the triangle inequality (`≤ 2 · OPT`).
  - **Christofides 1.5-Approximation:** Augments the MST with a minimum-weight perfect matching on odd-degree vertices (`w(M) ≤ 0.5 · OPT`), extracts a Hierholzer Eulerian circuit, and shortcuts repeated vertices (`≤ 1.5 · OPT`).

```mermaid
flowchart LR
    Graph["Metric Graph G = (V, E)"] --> MST["Prim Minimum Spanning Tree (≤ OPT)"]
    MST --> Odd["Identify Odd-Degree Vertices"]
    Odd --> Match["Min-Weight Perfect Matching (≤ 0.5 OPT)"]
    MST --> Euler["Eulerian Multigraph + Hierholzer Circuit"]
    Match --> Euler
    Euler -->|"Triangle-Inequality Shortcutting"| Tour["Hamiltonian Tour (≤ 1.5 OPT)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/algorithms-approximation-vertex-cover-tsp/poc.py
python3 -W error -m unittest discover -s Reports/algorithms-approximation-vertex-cover-tsp -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Vertex Cover Empirical Approximation Ratio (`ALG / OPT`)

| Graph Size (`p = 0.25`) | Exact `OPT` | 2-Approx Matching Ratio | High-Degree Greedy Ratio |
| :--- | ---: | ---: | ---: |
| `n = 12` | 4 | 2.000x | **1.000x** |
| `n = 16` | 7 | 1.714x | **1.000x** |
| `n = 20` | 12 | 1.500x | **1.000x** |
| `n = 24` | 15 | 1.333x | **1.000x** |

![Vertex Cover Approximation Ratio](charts/approx_vertex_cover_ratio.svg)

### 3.2 Metric TSP Empirical Approximation Ratio vs. Exact Held-Karp DP

| Instance Size | Exact `OPT` Length | MST 2-Approx Ratio | Christofides 1.5-Approx Ratio |
| :--- | ---: | ---: | ---: |
| `n = 8` | 262.62 | 1.209x | **1.002x** |
| `n = 10` | 271.29 | **1.023x** | 1.027x |
| `n = 12` | 327.79 | 1.202x | **1.075x** |
| `n = 14` | 332.44 | 1.173x | **1.115x** |

![Metric TSP Approximation Ratio](charts/approx_tsp_ratio.svg)
