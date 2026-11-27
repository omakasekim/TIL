# Distributed Deterministic Databases: Calvin Sequencer vs. 2PL + 2PC

> **Level:** PhD Year 1

## 1. Technical Overview

Traditional distributed OLTP databases combine Two-Phase Locking (2PL) with Two-Phase Commit (2PC), paying severe multi-RTT coordination latency and escalating deadlock/contention aborts under skewed multi-shard workloads. **Calvin** (Thomson et al., SIGMOD 2012) eliminates distributed commit protocols altogether via **deterministic transaction ordering**:

- **Global Sequencer Layer:** Batches incoming cross-shard transactions into a replicated, totally ordered epoch log *before* execution begins.
- **Deterministic Lock Manager:** Every shard acquires locks strictly in the global log order. Because all shards agree on the same lock-acquisition order, distributed deadlocks are impossible (0% contention aborts) and cross-shard transactions complete in a single read-forwarding RTT without 2PC `Prepare`/`Commit` round-trips.
- **Replica Determinism:** Independent replicas executing the same sequenced log converge to bit-for-bit identical shard states.

```mermaid
flowchart LR
    Txns["Incoming Multi-Shard Txns"] --> Seq["Calvin Sequencer (Total Epoch Log Order)"]
    Seq --> LM["Deterministic Lock Manager (Log-Order Grant, 0 Deadlocks)"]
    LM --> Exec["Deterministic Shard Execution (No 2PC, 1 RTT Cross-Shard)"]
    Exec --> Rep["Bit-for-Bit Identical Replicated State"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/distributed-deterministic-databases-calvin/poc.py
python3 -W error -m unittest discover -s Reports/distributed-deterministic-databases-calvin -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Contention Abort Rate & Cross-Shard RTTs (400 Txns, 4 Shards, 64 Keys)

| Hotspot Skew | Calvin Abort Rate | 2PL + 2PC Abort Rate | Calvin RTTs / Commit | 2PL + 2PC RTTs / Commit |
| :--- | ---: | ---: | ---: | ---: |
| `0%` (Uniform) | **0.0%** | 18.8% | **0.77** | 2.47 |
| `20%` | **0.0%** | 21.2% | **0.77** | 2.50 |
| `40%` | **0.0%** | 23.5% | **0.77** | 2.53 |
| `60%` | **0.0%** | 35.5% | **0.80** | 2.74 |
| `80%` (High Skew) | **0.0%** | 45.2% | **0.75** | 2.93 |

At 80% hotspot skew, Calvin sustains **0.0%** contention aborts (vs. 45.2% in 2PL+2PC) and cuts cross-shard network RTTs per commit by **3.9x** (0.75 vs. 2.93), with bit-for-bit replica determinism verified.

![Calvin vs 2PC Abort Rates](charts/calvin_vs_2pc_aborts.svg)

![Calvin vs 2PC Cross-Shard RTTs](charts/calvin_vs_2pc_rtts.svg)
