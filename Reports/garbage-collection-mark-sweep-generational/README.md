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

Both collectors get the same heap: 720 objects, split into 120 nursery and 600 old slots for the generational one. Work is counted in objects, not timed: mark-and-sweep counts every object traced and every slot swept, a minor GC counts only the objects it traces, as a copying nursery does.

| Collector | GC Cycles | Avg Pause Work | p95 Pause Work | Max Pause Work | Total GC Work | Reclaimed Objects |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Mark-and-Sweep | 6 | 1,041.50 | 1,197.0 | 1,197.0 | 6,249 | 2,391 |
| **Generational (Nursery + Old)** | **29** | **56.31** | **70.0** | **71.0** | **1,633** | 2,473 |

### 3.2 Total GC Work vs. Long-Lived Survival Rate (2,500 Allocations)

| Long-Lived Survival Ratio | Mark-and-Sweep Work | Generational Work | Work Reduction |
| :--- | ---: | ---: | ---: |
| 5% | 3,548 | **826** | 4.3× |
| 10% | 3,785 | **1,189** | 3.2× |
| 20% | 5,175 | **1,829** | 2.8× |
| 35% | 5,228 | **4,827** | 1.1× |
| 50% | **5,239** | 5,850 | 0.9× |

At 12% survival the generational collector does 3.8× less work in total and its average pause is 18× shorter. The gain depends on objects dying young: at 35% it is almost gone, and at 50% mark-and-sweep does less work, because survivors are traced in the nursery, promoted, and traced again in major GCs.

![GC Pause Work Comparison](charts/gc_pause_comparison.svg)

![Total GC Work vs Survival Rate](charts/survival_rate_scaling.svg)
