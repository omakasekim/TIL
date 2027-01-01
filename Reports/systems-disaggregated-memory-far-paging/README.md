# Disaggregated Far-Memory Paging & Adaptive Majority-Stride Prefetching

> **Level:** PhD Year 4

## 1. Technical Overview

Datacenter memory disaggregation pools unused DRAM across racks over RDMA (or CXL), allowing compute nodes with small local DRAM caches to run large working sets without OOM failures. However, a 4 KB demand page fault over RDMA costs ~3.5 $\mu$s compared to ~80 ns for local DRAM—making prefetch accuracy and eviction strategy decisive for effective latency:

- **Two-Tier Far-Memory Hierarchy:** Models a local DRAM LRU page cache (80 ns hit) backed by an RDMA far-memory pool (3,500 ns demand fault, 1,200 ns/page amortized batched prefetch, 2,800 ns dirty eviction writeback). Prefetches mostly run in the background: a fault is charged only 25% of each prefetched page (300 ns) and 15% of any writeback that prefetch causes (420 ns), and a prefetched page is assumed to have arrived by the time it is used.
- **Leap-Style Majority-Stride Prefetcher:** Records page-access address deltas across major faults and prefetch hits in a 16-entry sliding window, runs an $O(W)$-time $O(1)$-space **Boyer-Moore majority vote** to detect dominant access strides, and exponentially scales the RDMA prefetch batch window on hits while collapsing it on irregular pointer-chasing workloads.
- **Adaptive Clean-First Eviction:** Scans the oldest LRU slots to prefer evicting clean pages before dirty pages, keeping synchronous RDMA writebacks off the critical fault path.

```mermaid
flowchart LR
    A["Memory Access (Page ID)"] --> B{"In Local DRAM?"}
    B -- "Hit (80 ns)" --> C["Update LRU & Track Prefetch Hit"]
    B -- "Major Fault (3.5 us)" --> D["RDMA Demand Fetch"]
    D --> E["Boyer-Moore Majority Stride Vote"]
    E -- "Stride Found" --> F["Adaptive Batch RDMA Prefetch (k Pages)"]
    E -- "Irregular" --> G["Shrink Window (Avoid Thrashing)"]
    F --> H["Clean-First LRU Eviction"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/systems-disaggregated-memory-far-paging/poc.py
python3 -W error -m unittest discover -s Reports/systems-disaggregated-memory-far-paging -v
```

---

## 3. Benchmark Results & Visual Analysis

Simulated with these fixed costs over a 512-page working set (2,400 accesses per workload) comparing `Demand LRU`, `Leap Majority-Stride`, and `Adaptive Clean-First`:

### Workload Comparison at 25% Local DRAM

| Workload | Demand LRU Faults | Adaptive Clean-First Faults | Demand LRU Avg (ns) | Adaptive Avg (ns) | Speedup |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `sequential` | 2,400 | **148** | 4,110.8 | **690.7** | **5.95x** |
| `strided` | 2,400 | **154** | 4,242.7 | **736.3** | **5.76x** |
| `zipfian`* | 727 | **708** | 1,433.0 | **1,372.7** | **1.04x** |
| `hybrid` | 2,112 | **720** | 4,005.8 | **1,589.0** | **2.52x** |

\* `zipfian` is a two-level hot/cold approximation: 70% of accesses go to 15% of the pages.

### Local DRAM Ratio Sweep (Hybrid Workload)

| Local DRAM Ratio | Demand LRU Avg (ns) | Leap Prefetch Avg (ns) | Adaptive Clean-First Avg (ns) | Prefetch Accuracy |
| :--- | ---: | ---: | ---: | ---: |
| 12% DRAM | 4,288.2 | **1,912.4** | 1,935.8 | 81.0% |
| 25% DRAM | 4,005.8 | 1,613.7 | **1,589.0** | 73.3% |
| 50% DRAM | 3,349.0 | 1,295.6 | **1,277.0** | 79.2% |
| 75% DRAM | 812.7 | 486.3 | **467.4** | 86.6% |

Boyer-Moore majority-stride prefetching slashes major page faults by **93.8%** on sequential scans and **93.6%** on strided stencils (**5.76x–5.95x** latency speedup), while automatically shrinking its prefetch window on Zipfian pointer chasing so it never thrashes local DRAM.

![Far Memory Latency](charts/far_memory_latency.svg)

![Prefetch Fault Reduction](charts/prefetch_fault_reduction.svg)
