# Operating Systems: CPU Scheduling & Lock Synchronization

> **Level:** Undergraduate Year 3 (Computer Science)

## Overview

Modern operating system kernels must balance low-latency interactivity against throughput and fairness for CPU-bound workloads, while minimizing synchronization overhead under multi-core lock contention. This module implements three classical CPU schedulers — Round-Robin (RR), 3-Level Multi-Level Feedback Queue (MLFQ) with periodic priority boost, and Linux-style Completely Fair Scheduler (CFS) using `vruntime` min-heap scheduling with nice weights — alongside a 4-thread lock contention microbenchmark comparing naive busy-spin, exponential-backoff spinlock, and blocking OS mutexes.

## Architecture

```mermaid
flowchart LR
    subgraph Workload["Mixed Process Workload"]
        CPU["6 CPU-Bound Jobs (burst=60, w=1024)"]
        INT["6 Staggered Interactive Jobs (burst=6, w=2048)"]
    end
    subgraph Schedulers["Scheduler Policies"]
        RR["Round-Robin (q=8)"]
        MLFQ["3-Level MLFQ (q=2/6/16 + Boost)"]
        CFS["CFS Min-Heap (vruntime += 1024/w)"]
    end
    subgraph Metrics["Evaluated Metrics"]
        LAT["Interactive Response & Turnaround"]
        FAIR["Jain's Fairness Index"]
    end
    Workload --> Schedulers --> Metrics
```

## Measured Benchmarks

Run `python3 poc.py` to reproduce the exact metrics and regenerate the charts.

### CPU Scheduler Comparison (6 CPU-Bound + 6 Interactive Jobs)

| Policy | Interactive Avg Response (ticks) | Interactive Avg Turnaround (ticks) | Overall Avg Turnaround (ticks) | CPU Jain's Fairness |
|---|---:|---:|---:|---:|
| Round-Robin (`q=8`) | 58.67 | 64.67 | 225.33 | 0.9997 |
| 3-Level MLFQ | 1.17 | 40.67 | 205.50 | 0.9828 |
| CFS (`vruntime`) | 3.33 | 26.67 | 210.08 | 1.0000 |

### 4-Thread Lock Contention (8,000 Critical Sections)

| Lock Mechanism | Elapsed Time (ms) |
|---|---:|
| Naive Spinlock | 0.96 |
| Exponential-Backoff Spinlock | 0.95 |
| Blocking OS Mutex | 0.82 |

## Visualizations

![CPU Scheduler Comparison: Interactive Response & Turnaround](charts/scheduler_fairness_latency.svg)

![4-Thread Lock Contention Elapsed Time](charts/lock_contention_throughput.svg)

## Key Takeaways

- **MLFQ** achieves the fastest initial interactive response (`1.17` ticks vs. `58.67` for RR) by placing newly arrived tasks in the highest-priority queue and demoting long bursts.
- **CFS** achieves perfect CPU fairness (`1.0000` Jain's index) and the lowest interactive turnaround (`26.67` ticks) by weighting `vruntime` inversely to process priority.
- **Blocking Mutexes** avoid wasted busy-wait cycles under multi-threaded contention, completing 8,000 critical sections in `0.82 ms`.

## Verification

```bash
python3 Reports/operating-systems-scheduling-sync/poc.py
python3 -m unittest discover -s Reports/operating-systems-scheduling-sync -p "test_*.py"
```
