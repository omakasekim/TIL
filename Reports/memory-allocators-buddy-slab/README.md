# Memory Allocators: Buddy System, Slab Cache & First-Fit Free-List

> **Level:** Undergraduate Year 3 (Computer Science)

## Overview

Dynamic memory management requires balancing allocation speed, internal fragmentation, and external fragmentation under continuous allocation/deallocation churn. This module implements a power-of-2 Binary Buddy Allocator with XOR-address coalescing, a multi-class Slab Cache Allocator backed by 4 KiB pages, and a coalescing First-Fit Free-List baseline, evaluating all three on an identical 4,000-operation mixed-size workload.

## Architecture

```mermaid
flowchart LR
    Req["alloc(size) / free(addr)"] --> Buddy["Buddy Allocator (2^k Split & XOR Coalesce)"]
    Req --> Slab["Slab Cache (Fixed-Size Classes on 4 KiB Pages)"]
    Req --> FF["First-Fit Free-List (Address-Ordered Coalesce)"]
    Buddy --> Metrics["Throughput, Internal Frag %, OOM Count"]
    Slab --> Metrics
    FF --> Metrics
```

## Measured Benchmarks

Run `python3 poc.py` to reproduce the exact metrics and regenerate the charts.

### 4,000 Mixed-Size Allocation Churn Operations (64 KiB Arena)

| Allocator | Elapsed Time (ms) | Throughput (ops/ms) | Avg Internal Frag (%) | OOM Failures |
|---|---:|---:|---:|---:|
| Buddy Allocator | 1.571 | 2,546.4 | 39.60% | 513 |
| Slab Cache | 1.042 | 3,838.5 | 28.83% | 638 |
| First-Fit Free-List | 9.559 | 418.5 | 1.63% | 382 |

## Visualizations

![Memory Allocator Throughput](charts/allocator_throughput.svg)

![Internal Fragmentation vs. Elapsed Runtime](charts/allocator_fragmentation.svg)

## Key Takeaways

- **Slab Allocation** delivers the highest throughput (`3,838.5 ops/ms`, >9x faster than First-Fit) via $O(1)$ per-class free-slot pop/push while trimming internal fragmentation relative to power-of-2 Buddy (`28.83%` vs. `39.60%`).
- **Buddy Allocator** achieves $O(\log N)$ splitting and deterministic XOR coalescing (`2,546.4 ops/ms`), trading higher internal rounding overhead for zero linear free-list scans.
- **First-Fit** minimizes internal fragmentation (`1.63%`) but degrades to $O(N)$ list traversal under fragmentation churn (`9.559 ms`).

## Verification

```bash
python3 Reports/memory-allocators-buddy-slab/poc.py
python3 -m unittest discover -s Reports/memory-allocators-buddy-slab -p "test_*.py"
```
