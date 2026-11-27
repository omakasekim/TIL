# Database Internals: B+Tree Index & Relational Algebra Join Strategies

> **Level:** Undergraduate Year 3 (Computer Science)

## Overview

Relational database engines rely on balanced B+Tree indexes for logarithmic lookups and leaf-linked range scans, while query optimizers choose between Nested-Loop, Hash, and Index-Nested-Loop joins based on cardinality. This module implements an order-16 B+Tree with internal splits and leaf sibling pointers alongside Selection, Projection, Nested-Loop Join, Hash Join, and B+Tree Index Join operators.

## Architecture

```mermaid
flowchart LR
    Query["Relational Query (Select / Project / Join)"] --> Plan{"Execution Strategy"}
    Plan -->|"Full Scan"| NLJ["Nested-Loop Join O(N*M)"]
    Plan -->|"Hash Build+Probe"| HJ["In-Memory Hash Join O(N+M)"]
    Plan -->|"B+Tree Index"| IDX["B+Tree Lookup & Leaf-Linked Range Scan O(log N + K)"]
```

## Measured Benchmarks

Run `python3 poc.py` to reproduce the exact metrics and regenerate the charts.

### Range Query Latency (20 Queries over 4,000 Rows, Width = 80 Keys, Height = 4)

| Access Method | Total Time (ms) | Speedup |
|---|---:|---:|
| Full Table Scan | 3.804 | 1.0x |
| B+Tree Range Scan | 0.079 | 48.2x |

### Relational Join Scaling

| Table Size ($N = M$) | Nested-Loop Join (ms) | B+Tree Index Join (ms) | Hash Join (ms) |
|---:|---:|---:|---:|
| 150 | 0.358 | 0.040 | 0.028 |
| 300 | 1.532 | 0.093 | 0.048 |
| 500 | 5.199 | 0.153 | 0.073 |
| 800 | 13.826 | 0.242 | 0.112 |

## Visualizations

![Relational Join Scaling](charts/join_algorithm_scaling.svg)

![Range Query Latency: Full Table Scan vs. B+Tree](charts/btree_vs_full_scan.svg)

## Key Takeaways

- **B+Tree Range Scans** traverse only the height-4 path to `lo` and follow contiguous `next_leaf` pointers, running `48.2x` faster than full table scans (`0.079 ms` vs. `3.804 ms`).
- **Hash Join** scales linearly (`0.028 ms -> 0.112 ms`), outperforming quadratic Nested-Loop Join by `123x` at `N = 800` (`13.826 ms`).
- **B+Tree Index Join** (`0.242 ms` at `N = 800`) avoids building a transient hash table when a persistent index already exists.

## Verification

```bash
python3 Reports/relational-algebra-btree-index/poc.py
python3 -m unittest discover -s Reports/relational-algebra-btree-index -p "test_*.py"
```
