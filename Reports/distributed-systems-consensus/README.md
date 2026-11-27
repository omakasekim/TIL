# Graduate Distributed Systems: Raft Consensus, Vector Clocks & Consistent Hashing

> **Level:** Master's Year 1

## 1. Technical Overview

1. **Raft Consensus & Network Partition Fencing:** Enforces **Election Safety** (at most one leader per term) and **State Machine Safety** (identical committed log entries across nodes) via majority quorums (`> N/2`) and term-based fencing of stale partitioned leaders.
2. **Vector Clocks:** Captures partial causal order (`BEFORE`, `AFTER`, `EQUAL`, `CONCURRENT`) without synchronized physical clocks.
3. **Consistent Hashing with Virtual Nodes:** Minimizes key remapping during cluster membership changes (`~1/(N+1)` vs. `~N/(N+1)` for naive modulo hashing) while virtual nodes reduce per-node load skew.

```mermaid
flowchart LR
    subgraph Minority["Partitioned Minority (Nodes 0, 1)"]
        L0["Stale Leader 0 (Term 1) -> Commit Blocked"]
    end
    subgraph Majority["Majority Partition (Nodes 2, 3, 4)"]
        L2["New Leader 2 (Term 2) -> Quorum Commit OK"]
    end
    Majority -. "Partition Heals -> Node 0 Steps Down to Follower" .-> Minority
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Graduate/02-distributed-systems-consensus/poc.py
python3 -W error -m unittest discover -s Graduate/02-distributed-systems-consensus -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Cluster Scale-Out (8 → 9 Nodes, 10,000 Keys)

| Placement Strategy | Keys Remapped (%) | Load Std Dev (% of Mean) |
| :--- | ---: | ---: |
| Naive Modulo (`h % N`) | 88.94% | — |
| Consistent Ring (1 vnode) | 12.84% | 65.56% |
| Consistent Ring (16 vnodes) | 13.57% | 24.07% |
| **Consistent Ring (128 vnodes)** | **12.08%** | **11.38%** |

![Consistent Hashing Rebalance](charts/consistent_hashing_rebalance.svg)

![Consistent Hashing Skew](charts/consistent_hashing_skew.svg)
