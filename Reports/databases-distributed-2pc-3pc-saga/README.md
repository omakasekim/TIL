# Distributed Transactions: 2PC, 3PC & Saga Pattern

> **Level:** Master's Year 1

## 1. Technical Overview

Coordinating multi-service state mutations requires navigating fundamental trade-offs between **strong atomicity**, **blocking under coordinator failure**, and **round-trip latency**:

- **Two-Phase Commit (2PC):** Executes `Prepare` → `Commit/Abort` in 2 RTTs (`4N` messages). Guarantees strict atomic commit, but if the coordinator crashes after participants vote `YES` (`UNCERTAIN` state), all participants remain **blocked holding locks** until the coordinator recovers.
- **Three-Phase Commit (3PC):** Inserts a `PreCommit` phase (`3 RTTs`, `6N` messages) so that under fail-stop (non-partition) coordinator crashes, a replacement coordinator can deterministically commit any cohort that reached `PRECOMMIT` without blocking.
- **Orchestrated Saga Pattern:** Executes local sub-transactions `T1..TN` sequentially (`2N` messages) with zero distributed locks. If step `j` fails, the orchestrator executes compensating transactions `C(j-1)..C1` in reverse order to restore semantic consistency.

```mermaid
flowchart LR
    Coord["Coordinator / Orchestrator"] -->|"2PC: 2 RTTs"| P2["Blocks on Coord Crash in UNCERTAIN"]
    Coord -->|"3PC: 3 RTTs"| P3["PreCommit Enables Non-Blocking Fail-Stop Recovery"]
    Coord -->|"Saga: Local Txs"| PS["Zero Locks; Reverse Compensations C(j-1)..C1 on Failure"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/databases-distributed-2pc-3pc-saga/poc.py
python3 -W error -m unittest discover -s Reports/databases-distributed-2pc-3pc-saga -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Happy-Path Protocol Messages & Round-Trips

| Participants | 2PC Msgs (RTTs) | 3PC Msgs (RTTs) | Saga Msgs (RTTs) |
| :--- | ---: | ---: | ---: |
| 3 Services | 12 (2) | 18 (3) | **6** (3) |
| 5 Services | 20 (2) | 30 (3) | **10** (5) |
| 8 Services | 32 (2) | 48 (3) | **16** (8) |

![Distributed Tx Messages](charts/distributed_tx_messages.svg)

### 3.2 Coordinator Crash & Step-Failure Handling (8 Participants)

| Scenario | Final Outcome | Blocked Participants | Compensations Executed |
| :--- | :--- | ---: | ---: |
| 2PC (Coordinator Crash After Prepare) | `BLOCKED` | **8** | 0 |
| 3PC (Coordinator Crash After PreCommit) | `COMMITTED` | **0** | 0 |
| Saga (Failure at `T6`, after 5 committed steps) | `COMPENSATED` | **0** | 5 |

![Distributed Tx Blocking](charts/distributed_tx_blocking.svg)
