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

These are counts from a simulation: transactions run in waves of 8, a lock conflict aborts a transaction, and it retries in the next wave until it commits. The abort rate is the share of attempts that abort. Calvin runs the log one transaction at a time in order, so it has no lock conflicts by construction; the cost of replicating the log is not counted.

### 3.1 Contention Abort Rate & Cross-Shard RTTs (400 Txns, 4 Shards, 64 Keys)

| Hotspot Skew | Calvin Abort Rate | 2PL + 2PC Abort Rate | Calvin RTTs / Commit | 2PL + 2PC RTTs / Commit |
| :--- | ---: | ---: | ---: | ---: |
| `0%` (Uniform) | **0.0%** | 20.9% | **0.77** | 2.53 |
| `20%` | **0.0%** | 25.4% | **0.77** | 2.56 |
| `40%` | **0.0%** | 30.8% | **0.77** | 2.66 |
| `60%` | **0.0%** | 44.1% | **0.80** | 3.02 |
| `80%` (High Skew) | **0.0%** | 53.2% | **0.75** | 3.09 |

At 80% hotspot skew, Calvin sustains **0.0%** contention aborts (vs. 53.2% in 2PL+2PC) and cuts cross-shard network RTTs per commit by **4.1x** (0.75 vs. 3.09), with bit-for-bit replica determinism verified.

![Calvin vs 2PC Abort Rates](charts/calvin_vs_2pc_aborts.svg)

![Calvin vs 2PC Cross-Shard RTTs](charts/calvin_vs_2pc_rtts.svg)
