# Linux Kernel `v6.17–v7.2`: CPU Mitigations Grouping & Proxy Execution

> **Level:** Master's Year 2 / Kernel Systems Research

## 1. Technical Overview

This report analyzes and models two architectural changes introduced in Linux `v6.17` onward:

1. **Attack-Vector CPU Mitigation Grouping (`mitigations`):** Consolidates fragmented hardware-vulnerability boot parameters (`pti=on`, `spectre_v2=on`, `l1tf=full`, `mds=full`, `tsx_async_abort=full`, `nosmt`) into five threat-vector domains:
   - `user-to-user`
   - `user-to-kernel`
   - `guest-to-guest`
   - `guest-to-host` (hypervisor boundary)
   - `cross-thread` (SMT / Hyper-Threading boundary)
2. **Proxy Execution (Priority Inversion Mitigation):** Addresses unbounded priority inversion on non-`PREEMPT_RT` kernels by allowing the scheduler to select a blocked high-priority task and **donate its CPU execution context** to the lock-holding low-priority task until the lock is released.

```mermaid
flowchart LR
    subgraph Legacy["Standard Scheduling (Priority Inversion)"]
        H1["High-Prio Task H (Blocked on Mutex)"] -. "starved by M" .-> L1["Low-Prio Task L (Holds Mutex)"]
        M1["Medium-Prio Tasks M_0..M_k"] -->|"preempts L"| L1
    end
    subgraph Proxy["Proxy Execution (Linux v6.17+)"]
        H2["High-Prio Task H (Selected by Scheduler)"] ==>|"donates CPU execution context"| L2["Low-Prio Task L (Holds Mutex)"]
        L2 -->|"releases lock promptly"| H2
    end
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py):
  - **Mitigation Policy Resolver:** Maps active threat vectors to required mitigations and computes estimated syscall vs. VM-exit overhead across deployment profiles.
  - **Discrete-Event Scheduler Simulator:** Compares `standard` priority scheduling, `pi` (Priority Inheritance), and `proxy_exec` under scaling medium-priority CPU contention (`1, 2, 4, 8` background tasks).
- [`test_poc.py`](test_poc.py): Verifies vector isolation, invalid-vector rejection, and bounded high-priority response latency under Proxy Execution.

```bash
python3 Reports/01-kernel-mitigations-proxy-exec/poc.py
python3 -W error -m unittest discover -s Reports/01-kernel-mitigations-proxy-exec -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Attack-Vector Mitigation Overhead

| Deployment Profile | Enabled Mitigations | Syscall Overhead (%) | VM-Exit Overhead (%) |
| :--- | ---: | ---: | ---: |
| All On (Legacy Blanket) | 7 | 26.9% | 27.9% |
| Cloud Hypervisor | 7 | 26.9% | 27.9% |
| Dedicated App Server (`u2u`, `u2k`) | 4 | 11.8% | 7.5% |
| Single-Tenant Baremetal (`u2k`) | 4 | 11.8% | 7.5% |
| All Off (Unsafe Baseline) | 0 | 0.0% | 0.0% |

These are not measurements. The cost of each mitigation and the vectors it covers are fixed example values in `poc.py`, and the table adds them up.

![Attack-Vector Mitigation Overhead](charts/mitigations_overhead.svg)

### 3.2 Priority Inversion vs. Proxy Execution

| Medium-Priority Contenders | Standard Response (ticks) | Priority Inheritance (ticks) | Proxy Execution (ticks) | Proxy Donated Ticks |
| :--- | ---: | ---: | ---: | ---: |
| 1 Mid Task | 42 | 17 | **17** | 10 |
| 2 Mid Tasks | 67 | 17 | **17** | 10 |
| 4 Mid Tasks | 117 | 17 | **17** | 10 |
| 8 Mid Tasks | 217 | 17 | **17** | 10 |

![Proxy Execution Latency Scaling](charts/proxy_execution_latency.svg)

![High-Priority Wait Breakdown](charts/proxy_exec_4mid.svg)
