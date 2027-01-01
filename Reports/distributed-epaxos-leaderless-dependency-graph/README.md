# EPaxos (Egalitarian Paxos): Leaderless Consensus & Dependency Graph Execution

> **Level:** PhD Year 3

## 1. Technical Overview

Egalitarian Paxos (EPaxos) eliminates the single-leader WAN bottleneck of Multi-Paxos by allowing **any** geo-distributed replica to act as the command leader for its local clients:

- **1-RTT Fast Path:** The command leader broadcasts `PreAccept` to a fast quorum ($F + \lfloor (F+1)/2 \rfloor = 3$ replicas in a 5-region cluster). If all fast-quorum replicas agree on the interfering dependency set `deps`, the command commits in a single local-quorum WAN RTT.
- **2-RTT Slow Path:** When concurrent conflicting commands race on a shared key and fast-quorum replicas report differing `deps`, the leader merges the union of dependencies and runs a classic Paxos `Accept` round to a majority quorum ($F + 1 = 3$).
- **Deterministic Execution via Tarjan's SCC:** Because concurrent conflicting commands can form mutual dependency cycles, every replica executes the committed dependency graph by computing Strongly Connected Components (SCCs) in reverse topological order and sorting within each SCC by `(seq, replica_id, instance_id)` — guaranteeing an identical linearizable execution order across all replicas regardless of arrival order.

```mermaid
flowchart LR
    C["Local Client Request"] --> L["Any Replica (Command Leader)"]
    L --> PA["PreAccept to Fast Quorum (1 RTT)"]
    PA -->|"Identical deps (No Conflict)"| FP["Fast Path Commit (1 RTT)"]
    PA -->|"Differing deps (Conflict Race)"| SP["Paxos-Accept to Majority (2 RTT)"]
    FP --> DG["Committed Dependency Graph"]
    SP --> DG
    DG --> SCC["Tarjan SCC -> Sort by (seq, cmd_id)"]
    SCC --> EX["Deterministic Linearizable Execution"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/distributed-epaxos-leaderless-dependency-graph/poc.py
python3 -W error -m unittest discover -s Reports/distributed-epaxos-leaderless-dependency-graph -v
```

---

## 3. Benchmark Results & Visual Analysis

Latencies are computed from a fixed table of round-trip times between the five regions, not measured on a network.

### 3.1 5-Region WAN Commit Latency: EPaxos vs. Single-Leader Multi-Paxos (`us-east` leader, 200 commands/level)

| Conflict Rate | EPaxos Avg Latency (ms) | Multi-Paxos Avg Latency (ms) | EPaxos 1-RTT Fast Path (%) | Deterministic SCC Order Verified |
| :--- | ---: | ---: | ---: | :---: |
| `0%` | **`137.1`** | `165.9` | **`100.0%`** | Yes |
| `5%` | **`147.1`** | `174.1` | `97.0%` | Yes |
| `15%` | **`159.0`** | `174.3` | `88.5%` | Yes |
| `30%` | **`167.8`** | `171.6` | `81.0%` | Yes |
| `50%` | `188.8` | **`166.4`** | `61.0%` | Yes |

Under low-to-moderate conflict (`0%–30%`), EPaxos beats single-leader Multi-Paxos by avoiding cross-region leader forwarding; at `50%` hot-key contention, frequent 2-RTT slow-path fallbacks erase the fast-path advantage.

![EPaxos vs Multi-Paxos WAN Latency](charts/epaxos_vs_multipaxos_latency.svg)

![EPaxos Fast Path Rate](charts/epaxos_fast_path_rate.svg)
