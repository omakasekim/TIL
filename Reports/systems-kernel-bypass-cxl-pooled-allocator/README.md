# Kernel-Bypass CXL 3.0 Pooled Memory Allocator & Hot-Page Tiering

> **Level:** PhD Year 5

## 1. Technical Overview

**Compute Express Link (CXL 3.0) Type-3 memory pooling** disaggregates DRAM behind a hardware-coherent switch fabric so multiple hosts dynamically lease 2 MB huge-page slabs rather than stranding statically partitioned local DRAM:

- **Static Local Partitioning:** Isolates each host to fixed DRAM; skewed multi-tenant bursts strand idle memory on cold hosts while hot hosts spill into NVMe swap (`~18,500 ns` latency).
- **Kernel-Path NUMA Page-Fault Migration:** Traps accesses on `PROT_NONE` hint pages in the OS kernel, incurring page-fault handling, TLB shootdowns, and synchronous page copies (`~4,800 ns` per fault).
- **Kernel-Bypass CXL.mem Tiered Allocator:** Performs direct user-space cacheline loads/stores over CXL.mem (`~210 ns` 1-hop) without OS traps, paired with asynchronous epoch-based hot-page promotion into local DRAM (`~85 ns`).

```mermaid
flowchart LR
    APP["User-Space Workload (Skewed Hot/Cold Accesses)"] --> LOCAL["Local DRAM Tier (85 ns)"]
    APP -->|Direct CXL.mem Load/Store| POOL["CXL 3.0 Type-3 Shared Slab Pool (210 ns)"]
    POOL -->|Async Epoch Promotion| LOCAL
    POOL --- H2["Host 2 / Host 3 / Host 4 Dynamic Slab Leases"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/systems-kernel-bypass-cxl-pooled-allocator/poc.py
python3 -W error -m unittest discover -s Reports/systems-kernel-bypass-cxl-pooled-allocator -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Effective Memory Access Latency Across Local DRAM Working-Set Ratios (6,000 Accesses, 85% to the Hottest 25% of Pages)

Simulated with the fixed latencies above. Background promotion copies are not charged to any access.

| Local DRAM Ratio | Static Partition Avg (ns) | Kernel Fault Migrate Avg (ns) | Kernel-Bypass CXL Avg (ns) | Kernel-Bypass CXL p99 (ns) |
| :--- | ---: | ---: | ---: | ---: |
| `20%` | `17,748.1` | `1,681.0` | `131.5` | `210.0` |
| `35%` | `17,232.4` | `705.8` | `109.5` | `210.0` |
| `50%` | `16,719.9` | `569.9` | `105.9` | `210.0` |
| `70%` | `16,047.7` | `389.9` | `100.9` | `210.0` |
| `90%` | `6,471.9` | `193.4` | `89.9` | `210.0` |

### 3.2 Multi-Tenant Cluster Utilization (4 Hosts, 256 GB Total Capacity)

| Workload Scenario | Static Fulfilled (%) | CXL 3.0 Pooled Fulfilled (%) | Static Stranded (GB) | CXL 3.0 Stranded (GB) |
| :--- | ---: | ---: | ---: | ---: |
| `Balanced` | `100.0%` | `100.0%` | `0.0` | `0.0` |
| `1-Hot Host` | `68.8%` | `100.0%` | `80.0` | `0.0` |
| `2-Hot Hosts` | `65.6%` | `90.6%` | `88.0` | `24.0` |
| `Burst Spike` | `59.4%` | `96.9%` | `104.0` | `8.0` |

- **Latency & Elasticity Gains:** At `35%` local DRAM fit, Kernel-Bypass CXL.mem achieves `109.5 ns` average latency (`6.45x` faster than kernel page-fault migration at `705.8 ns`), while eliminating up to `96 GB` of stranded cluster memory under burst skew (`96.9%` vs `59.4%` demand fulfilled).

![Effective Memory Access Latency](charts/cxl_access_latency.svg)

![Cluster Memory Utilization](charts/cxl_cluster_utilization.svg)
