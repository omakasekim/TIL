# Kernel RCU (Read-Copy-Update) & Quiescent-State Reclamation

> **Level:** Master's Year 1

## 1. Technical Overview

Read-Copy-Update (RCU) is a kernel synchronization primitive designed for read-mostly concurrent data structures (routing tables, dentry caches, BPF maps):

- **Zero-Overhead Readers:** Unlike a global spinlock or reader-writer lock (`RWLock`)—which both perform atomic read-modify-write instructions on a shared cache line and trigger MESI coherence traffic across cores—RCU readers perform no shared writes, allowing linear multi-core read scaling.
- **Copy-Update-Publish Writers:** Writers allocate a new immutable version of the record, mutate the private copy, and atomically swing the published pointer (`rcu_assign_pointer`).
- **Quiescent-State-Based Reclamation (QSBR):** Retired versions are queued onto a deferred callback list (`call_rcu`) and only freed after a **grace period**—once every CPU core has passed through a quiescent state (outside an `rcu_read_lock` critical section), guaranteeing zero use-after-free faults.

```mermaid
flowchart LR
    Reader["RCU Reader (rcu_read_lock)"] -->|"Atomic Pointer Load"| Cur["Current Version v(k)"]
    Writer["RCU Writer"] -->|"1. Copy & Mutate"| New["New Version v(k+1)"]
    New -->|"2. Atomic Publish"| Cur
    Cur -->|"3. Defer Old v(k)"| Q["Deferred Callback Queue"]
    Q -->|"4. All Cores Pass Quiescent State"| Free["Safe Memory Reclamation"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/kernel-rcu-read-copy-update/poc.py
python3 -W error -m unittest discover -s Reports/kernel-rcu-read-copy-update -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Read-Mostly Throughput Scaling (95% Reads, 8,000 Ops, Modelled)

These figures come from the cycle-cost model in `simulate_sync_cost`, not from locks running on real cores. Each operation is charged a fixed number of cycles plus a cache-line penalty that grows with the core count. The constants are assumptions, so read the trend, not the absolute values.

| Core Count | Spinlock (Mops/s) | RWLock (Mops/s) | RCU QSBR (Mops/s) |
| :--- | ---: | ---: | ---: |
| 2 Cores | 78.36 | 145.60 | **797.62** |
| 4 Cores | 33.59 | 100.65 | **1,436.31** |
| 8 Cores | 15.68 | 62.94 | **2,443.46** |
| 16 Cores | 7.59 | 36.00 | **3,605.20** |

![RCU Read Scaling](charts/rcu_read_scaling.svg)

### 3.2 Grace-Period Reclamation Dynamics (8 Cores, 400 Ticks)

| Write Probability | Total Writes | Reclaimed | Peak Deferred | Avg Grace Period (Epochs) |
| :--- | ---: | ---: | ---: | ---: |
| 5% | 14 | 14 | 2 | 1.21 |
| 15% | 60 | 60 | 4 | 1.62 |
| 30% | 118 | 118 | 5 | 2.36 |
| 50% | 208 | 208 | 8 | 3.33 |

![RCU Grace Period Reclamation](charts/rcu_grace_period_reclamation.svg)
