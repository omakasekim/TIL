# Distributed Consensus: Single-Decree Paxos & Multi-Paxos

> **Level:** Master's Year 1

## 1. Technical Overview

Paxos solves fault-tolerant consensus across `2f + 1` asynchronous crash-stop nodes by enforcing **quorum intersection** between Phase 1 (Prepare/Promise) and Phase 2 (Accept/Accepted):

- **Single-Decree Synod Paxos (2 RTTs per decision):** Every proposal runs Phase 1a/1b to collect promises from a majority quorum and adopts the value associated with the highest previously accepted ballot, guaranteeing safety even under competing proposers.
- **Multi-Paxos (1 RTT steady state):** A stable leader runs Phase 1 once across all future log slots. Subsequent log entries skip Phase 1 and commit directly in Phase 2 (`Accept` / `Accepted`), cutting message complexity and commit latency nearly in half. Upon leader crash, a new leader runs Phase 1 to recover and replay any previously accepted slots before appending new entries.

```mermaid
sequenceDiagram
    participant L as Leader / Proposer
    participant Q as Majority Quorum (N/2 + 1)
    Note over L,Q: Phase 1 (Run once per leader in Multi-Paxos)
    L->>Q: Prepare(ballot)
    Q-->>L: Promise(highest_accepted_ballot, value)
    Note over L,Q: Phase 2 (1 RTT per log slot in steady state)
    L->>Q: Accept(slot, ballot, value)
    Q-->>L: Accepted(slot, ballot)
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/distributed-paxos-multi-paxos/poc.py
python3 -W error -m unittest discover -s Reports/distributed-paxos-multi-paxos -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Messages per Committed Slot (50 Replicated Log Entries)

| Cluster Size | Basic Paxos (msgs/slot) | Multi-Paxos (msgs/slot) | Message Savings |
| :--- | ---: | ---: | ---: |
| 3 Nodes | 12.00 | **6.12** | 49.0% |
| 5 Nodes | 20.00 | **10.20** | 49.0% |
| 7 Nodes | 28.00 | **14.28** | 49.0% |

![Paxos Messages per Commit](charts/paxos_messages_per_commit.svg)

### 3.2 Total Consensus Round-Trips (50 Slots, 5-Node Cluster)

| Protocol Mode | Total RTTs |
| :--- | ---: |
| Basic Paxos (2 RTTs/slot) | 100 |
| **Multi-Paxos (Steady State)** | **51** |
| Multi-Paxos (1 Mid-Run Leader Failover) | 77 |

![Paxos Latency RTTs](charts/paxos_latency_rtts.svg)
