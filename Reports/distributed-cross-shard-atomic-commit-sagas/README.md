# Cross-Shard Atomic Commit: 2PC vs. Compensating Sagas vs. TCC

> **Level:** PhD Year 5

## 1. Technical Overview

Coordinating multi-shard transactions requires navigating the fundamental trade-off between **strict serializable isolation** and **lock-free throughput under contention**:

- **Two-Phase Commit (2PC):** Acquires exclusive locks across all participating shards during the Prepare phase and holds them across multiple network RTTs until Commit/Abort completes. Guarantees `0` isolation anomalies, but lock holding causes severe queueing collapse on hot accounts.
- **Compensating Saga:** Decomposes a distributed transaction into local per-shard ACID steps that release locks immediately; if a downstream shard aborts, semantic compensating transactions undo prior steps in reverse order. Sustains high throughput, but exposes intermediate uncommitted states (dirty-read anomalies) while in flight.
- **Try-Confirm-Cancel (TCC):** Isolates pending transfers using explicit semantic reservations (`reserved` hold balance) during the `Try` phase, then atomically finalizes (`Confirm`) or releases (`Cancel`) without holding exclusive cross-shard locks—achieving Saga-class throughput with `0` dirty-read/double-spend anomalies.

```mermaid
flowchart LR
    TX["Cross-Shard Transfer (Shard A -> Shard B)"] --> P2PC["2PC: Exclusive Locks Held Across 2 RTTs (0 Anomalies, Low TPS)"]
    TX --> SAGA["Saga: Local Commit + Reverse Compensation (High TPS, Intermediate Anomalies)"]
    TX --> TCC["TCC: Semantic Reservation Try -> Confirm/Cancel (High TPS, 0 Anomalies)"]
    P2PC --> INV["Strict Global Balance Conservation Verified"]
    SAGA --> INV
    TCC --> INV
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/distributed-cross-shard-atomic-commit-sagas/poc.py
python3 -W error -m unittest discover -s Reports/distributed-cross-shard-atomic-commit-sagas -v
```

---

## 3. Benchmark Results & Visual Analysis

All times come from a queueing model, not from a real cluster: 4 ms round trip, 0.8 ms local commit, one new transfer every 0.35 ms. A Saga anomaly is a transfer whose source account another transaction used while the transfer was half done. 2PC and TCC have none by design: 2PC keeps the account locked, TCC shows the pending amount as `reserved`.

### 3.1 Throughput, P95 Latency & Isolation Anomalies Across Contention Levels (400 Cross-Shard Txs, 15% Downstream Abort)

| Hot-Key Ratio | 2PC TPS | Saga TPS | TCC TPS | 2PC P95 (ms) | Saga P95 (ms) | TCC P95 (ms) | Anomalies (2PC / Saga / TCC) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| `10% hot` | `1,400.8` | `2,466.3` | `2,432.7` | `82.30` | `6.40` | `7.45` | `0 / 40 / 0` |
| `30% hot` | `543.2` | `2,332.0` | `2,301.1` | `387.55` | `10.05` | `11.80` | `0 / 70 / 0` |
| `50% hot` | `300.4` | `1,807.9` | `1,815.4` | `903.30` | `41.10` | `43.05` | `0 / 145 / 0` |
| `70% hot` | `181.1` | `1,019.9` | `1,013.8` | `1,609.85` | `176.60` | `178.60` | `0 / 189 / 0` |

- **Contention Resilience:** At `70%` hot-key contention, `2PC` throughput drops by `7.7x` (`1,400.8` to `181.1 tx/s`) with `1,609.85 ms` P95 latency, whereas `TCC` delivers `5.60x` higher throughput (`1,013.8 tx/s`) and `9.0x` lower P95 latency (`178.60 ms`) while maintaining `0` isolation anomalies and exact global balance conservation.

![Cross-Shard Throughput vs Contention](charts/protocol_throughput_contention.svg)

![Cross-Shard P95 Latency](charts/protocol_latency_and_anomalies.svg)
