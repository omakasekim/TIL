# Advanced Compilers: Graph Coloring vs. Linear Scan Register Allocation

> **Level:** Undergraduate Year 4 (Computer Science)

## 1. Technical Overview

Register allocation maps an unbounded set of virtual registers in a compiler's intermediate representation (IR) onto a fixed set of $K$ physical CPU registers while minimizing memory spill traffic. This module compares the two dominant production register allocation algorithms:

1. **Chaitin–Briggs Graph Coloring:** Runs backward iterative liveness analysis to construct an undirected interference graph $G = (V, E)$, then repeatedly simplifies nodes with degree $< K$, marks potential spills using a loop-weighted heuristic ($\text{weight}(v)/\deg(v)$), and assigns colors during the select phase.
2. **Poletto–Sarkar Linear Scan:** Collapses liveness sets into contiguous `[start, end]` live intervals and sweeps in a single $O(N \log K)$ pass, expiring finished intervals and spilling the active interval with the furthest endpoint when all $K$ registers are occupied.

```mermaid
flowchart LR
    IR["3-Address IR + Loop CFG"] --> Live["Backward Liveness Analysis (IN/OUT)"]
    Live --> IG["Interference Graph G=(V,E)"]
    Live --> IV["Live Intervals [start, end]"]
    IG --> CB["Chaitin-Briggs (Simplify -> Spill -> Select)"]
    IV --> LS["Linear Scan (Active Set Expiry)"]
    CB --> Out["Physical Reg Map + Spill Set"]
    LS --> Out
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Generates a deterministic 120-instruction, 28-variable 3-address IR program with two loop back-edges, runs fixed-point liveness analysis, builds both the interference graph (378 edges) and live intervals, and benchmarks Chaitin–Briggs vs. Linear Scan across $K \in \{2, 4, 6, 8, 12\}$ physical registers.
- [`test_poc.py`](test_poc.py): Verifies coloring validity (no two interfering variables share a register), zero spills when $K \ge |V|$, monotonic spill reduction, and lower loop-weighted spill cost for Chaitin–Briggs.

```bash
uv run --python 3.12 python -W error Reports/advanced-compilers-register-allocation/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/advanced-compilers-register-allocation -v
```

---

## 3. Benchmark Results & Visual Analysis

| Physical Registers ($K$) | Chaitin–Briggs Spills | Linear Scan Spills | CB Spill Cost | LS Spill Cost | CB Time ($\mu$s) | LS Time ($\mu$s) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `K=2` | 26 | 26 | **1,875.0** | 2,028.0 | 120.58 | **10.75** |
| `K=4` | 24 | 24 | **1,639.0** | 1,873.0 | 103.88 | **10.04** |
| `K=6` | 22 | 22 | **1,433.0** | 1,689.0 | 100.62 | **11.29** |
| `K=8` | 20 | 20 | **1,246.0** | 1,475.0 | 100.83 | **13.79** |
| `K=12` | 16 | 16 | **923.0** | 1,141.0 | 98.96 | **17.46** |

Every pair of variables interferes somewhere in this program, so the graph is complete (378 = 28·27/2 edges) and both allocators must spill exactly $28 - K$ variables. They differ only in which ones. Chaitin–Briggs reduces loop-weighted spill cost by **8% at $K=2$ up to 19% at $K=12$** by keeping hot loop variables in registers, while Linear Scan executes about **6–11× faster**, explaining why JIT compilers (HotSpot C1, V8 Sparkplug/Baseline, Cranelift) favor Linear Scan whereas ahead-of-time optimizing compilers (LLVM/GCC) use graph coloring.

![Register Spills Comparison](charts/register_spills_comparison.svg)

![Loop-Weighted Spill Cost Scaling](charts/spill_cost_scaling.svg)
