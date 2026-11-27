# Linux `sched_ext` (eBPF Extensible Scheduler): Tail Latency & Workload-Aware Dispatch

> **Level:** PhD Year 4

## 1. Technical Overview

Linux `sched_ext` allows developers to load verified eBPF scheduling policies directly into the kernel via customizable Dispatch Queues (DSQs) without recompiling the scheduler core. Under mixed datacenter workloads—where short latency-critical RPCs share CPU cores with long-running batch jobs—policy choice determines tail latency by an order of magnitude:

- **`scx_simple` (Global FIFO DSQ):** Work-conserving global FIFO dispatch minimizes context switches and migrations, but suffers severe head-of-line (HoL) blocking whenever CPU-bound batch jobs saturate cores.
- **`EEVDF` (Earliest Eligible Virtual Deadline First):** Tracks fair virtual runtime (`vruntime`) and enforces time-sliced virtual deadlines, eliminating HoL blocking at the cost of higher cross-core migration overhead.
- **`scx_lavd` (Latency-Criticality-Aware Virtual Deadline):** Compresses virtual deadlines for latency-critical RPC tasks while probing top DSQ candidates for cache-affine core reuse, preserving sub-millisecond RPC tail latency while cutting migrations and improving batch turnaround over vanilla EEVDF.

```mermaid
flowchart LR
    A["Incoming Tasks (70% RPC + 30% Batch)"] --> B["eBPF enqueue() Hook"]
    B --> C["Virtual Deadline + Latency Criticality"]
    C --> D["Dispatch Queue (DSQ)"]
    D --> E["Cache-Affine Core Selection"]
    E --> F["4-Core Execution & Preemption Slice"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/systems-ebpf-sched-ext-workload-tail/poc.py
python3 -W error -m unittest discover -s Reports/systems-ebpf-sched-ext-workload-tail -v
```

---

## 3. Benchmark Results & Visual Analysis

Measured across 1,200 mixed tasks (70% short RPC ~120 $\mu$s, 30% heavy batch ~2,400 $\mu$s) on 4 cores from 50% to 92% cluster utilization:

| Utilization | `scx_simple` RPC p99 ($\mu$s) | `EEVDF` RPC p99 ($\mu$s) | `scx_lavd` RPC p99 ($\mu$s) | `scx_lavd` Batch Avg ($\mu$s) | `EEVDF` vs. `scx_lavd` Migrations |
| :--- | ---: | ---: | ---: | ---: | ---: |
| 50% Load | 2,359.3 | 321.7 | **321.6** | 2,659.7 | 1,327 vs. **1,059** |
| 70% Load | 11,488.0 | 440.9 | **397.5** | 3,140.4 | 1,661 vs. **1,277** |
| 85% Load | 14,837.1 | 485.4 | **440.9** | 8,345.2 | 2,319 vs. **1,593** |
| 92% Load | 16,544.5 | 467.9 | **463.7** | 10,863.7 | 2,201 vs. **1,591** |

At 92% cluster utilization, `scx_lavd` cuts RPC p99 tail latency by **35.7x** compared to global FIFO (`scx_simple`: 16,544.5 $\mu$s $\to$ 463.7 $\mu$s) while also reducing cross-core migrations by **27.7%** and batch turnaround by **13.1%** relative to `EEVDF`.

![sched_ext Tail Latency](charts/sched_ext_tail_latency.svg)

![sched_ext Latency Percentiles](charts/sched_ext_latency_percentiles.svg)
