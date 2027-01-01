# Databases: Learned Indexes (2-Stage RMI) vs. B+Tree

> **Level:** Master's Year 2

## 1. Technical Overview

A sorted index maps a search key $k$ to its rank position $\text{pos}(k) \in [0, N-1]$—which is mathematically equivalent to approximating the **Cumulative Distribution Function (CDF)** of the key dataset: $\text{pos}(k) \approx F(k) \cdot N$.

Traditional **B+Trees** partition the key space into discrete pages and traverse $O(\log_B N)$ internal separator nodes, consuming significant RAM for internal keys and child pointers. A **2-Stage Recursive Model Index (RMI)** replaces internal tree nodes with lightweight regression models:
1. **Stage 1 (Root Model):** Maps key $k$ to one of $M$ Stage 2 leaf linear models via a single affine transform.
2. **Stage 2 (Leaf Linear Models):** Each leaf fits an OLS line $\hat{p} = a_m k + b_m$ over its assigned slice and records its exact maximum prediction error $\varepsilon_m$.
3. **Bounded Last-Mile Search:** Point lookup executes binary search strictly inside $[\hat{p} - \varepsilon_m, \hat{p} + \varepsilon_m]$, guaranteeing exact correctness with far fewer comparisons and a fraction of the index footprint.

```mermaid
flowchart LR
    Key["Search Key k"] --> Root["Stage 1 Root Model: m = floor(a0*k + b0)"]
    Root --> Leaf["Stage 2 Leaf Model m: p_hat = a_m*k + b_m"]
    Leaf --> Search["Bounded Binary Search in [p_hat - max_err, p_hat + max_err]"]
    Search --> Hit["Exact Key Index (or -1)"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements a 2-stage OLS `TwoStageRMI` (64 leaf models) with exact per-leaf error bounds and a compact `BPlusTreeIndex` (fanout 32), benchmarking index memory footprint and average key comparisons across 8,192-key Uniform, Lognormal, and Clustered distributions.
- [`test_poc.py`](test_poc.py): Verifies 100% lookup equivalence (present and absent keys) between RMI and B+Tree, and confirms lower memory footprint and fewer key comparisons for RMI on smooth CDFs.

```bash
uv run --python 3.12 python -W error Reports/databases-learned-indexes-rmi/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/databases-learned-indexes-rmi -v
```

---

## 3. Benchmark Results & Visual Analysis

| Key Distribution | Keys | B+Tree Index (B) | 2-Stage RMI (B) | Memory Reduction | B+Tree Avg Comps | RMI Avg Comps |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `Uniform` | 8,192 | 4,224 | **1,300** | **3.25×** | 12.55 | **3.16** |
| `Lognormal` | 8,192 | 4,224 | **1,300** | **3.25×** | 12.57 | **4.45** |
| `Clustered` | 8,151 | 4,208 | **1,300** | **3.24×** | 12.52 | **3.90** |

The 2-Stage RMI shrinks index metadata by **3.2×** (1.27 KiB vs. 4.13 KiB) while cutting average key comparisons by **2.8×–4.0×**. The long lognormal tail (4.45 comparisons) and the abrupt gaps between clusters (3.90) widen the leaf error bounds compared with uniform keys (3.16), illustrating the core trade-off between CDF smoothness and model granularity.

![RMI vs B+Tree Memory Footprint](charts/rmi_vs_btree_memory.svg)

![RMI vs B+Tree Comparisons](charts/rmi_vs_btree_comparisons.svg)
