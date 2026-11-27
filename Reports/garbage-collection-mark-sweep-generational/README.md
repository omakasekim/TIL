# Garbage Collection: Stop-the-World Mark-and-Sweep vs. Generational GC

> **Level:** Undergraduate Year 4 (Computer Science)

## 1. Technical Overview

Modern managed runtimes exploit the **Weak Generational Hypothesis** — most allocated objects die shortly after creation — to decouple collection pause times from total live heap size:

1. **Stop-the-World Mark-and-Sweep:** Every collection traces the entire live object graph from the root set and sweeps all heap slots, making pause work proportional to total live + dead heap occupancy.
2. **Generational Collector (Nursery + Old Gen):** Allocates new objects into a small nursery. **Minor GCs** scan only roots plus a **remembered set** maintained by a **write barrier** whenever an old-generation object stores a reference to a young object. Objects surviving `promotion_age` minor cycles are promoted to the old generation, deferring expensive Major GCs.

```mermaid
flowchart LR
    Alloc["New Allocation"] --> Nursery["Nursery (Gen 0)"]
    Nursery -->|"Minor GC (Roots + Remembered Set)"| Dead["Reclaimed (~88%)"]
    Nursery -->|"age >= promotion_age"| Old["Old Generation (Gen 1)"]
    Old -. "Write Barrier (old -> young ref)" .-> RemSet["Remembered Set"]
    RemSet --> Nursery
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements both `MarkSweepHeap` and `GenerationalHeap` with cycle-safe graph tracing, write barriers, remembered-set maintenance, and object aging/promotion. Benchmarks 3,000 allocations at 12% long-lived survival and sweeps survival ratios from 5% to 50%.
- [`test_poc.py`](test_poc.py): Verifies cyclic garbage reclamation, write-barrier correctness for old-to-young pointers across minor GCs, and pause-work reduction.

```bash
uv run --python 3.12 python -W error Reports/garbage-collection-mark-sweep-generational/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/garbage-collection-mark-sweep-generational -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Pause Work Under Weak Generational Hypothesis (3,000 Allocations, 12% Long-Lived)

| Collector | GC Cycles | Avg Pause Work | p95 Pause Work | Max Pause Work | Total GC Work | Reclaimed Objects |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Mark-and-Sweep | 410 | 928.21 | 973.0 | 978.0 | 380,567 | 2,551 |
| **Generational (Nursery + Old)** | **29** | **56.31** | **70.0** | **71.0** | **1,633** | 2,473 |

### 3.2 Total GC Work vs. Long-Lived Survival Rate (2,500 Allocations)

| Long-Lived Survival Ratio | Mark-and-Sweep Work | Generational Work | Work Reduction |
| :--- | ---: | ---: | ---: |
| 5% | 4,214 | **826** | 5.1× |
| 10% | 6,940 | **1,189** | 5.8× |
| 20% | 14,069 | **1,829** | 7.7× |
| 35% | 13,178 | **4,827** | 2.7× |
| 50% | 13,135 | **5,850** | 2.2× |

![GC Pause Work Comparison](charts/gc_pause_comparison.svg)

![Total GC Work vs Survival Rate](charts/survival_rate_scaling.svg)
