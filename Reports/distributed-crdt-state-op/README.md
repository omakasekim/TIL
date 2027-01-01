# Conflict-Free Replicated Data Types (State, Op & Delta CRDTs)

> **Level:** Master's Year 1

## 1. Technical Overview

CRDTs achieve **Strong Eventual Consistency (SEC)** without coordination or consensus locks: any two replicas that have received the same set of updates converge to the exact same state regardless of message reordering, duplication, or temporary partitions.

- **State-Based CvRDTs (`PN-Counter`, `OR-Set`):** Replicas merge states via a join-semilattice operation `⊔` that is **commutative**, **associative**, and **idempotent**. The Observed-Remove Set (`OR-Set`) tags each addition with a unique causal dot `(replica_id, seq)` so concurrent add vs. remove resolves deterministically with add-wins semantics.
- **Delta-State CRDTs:** Instead of shipping the entire accumulated state on every anti-entropy sync (`O(N)` per update), delta-mutators emit minimal delta-states that preserve semilattice merge semantics at op-based bandwidth efficiency.
- **Operation-Based CmRDT:** Broadcasts each add with its dot and each remove with the dots it observed. It needs exactly-once causal delivery, and in return keeps no tombstones.
- **Epidemic Gossip Convergence:** Random peer-to-peer push-pull gossip converges in `O(log N)` rounds.

```mermaid
flowchart LR
    R1["Replica 1: add(apple, r1:1)"] -->|"Delta or Full State"| Merge["Semilattice Join (⊔)"]
    R2["Replica 2: remove(apple) + add(apple, r2:1)"] -->|"Concurrent Partition"| Merge
    Merge -->|"Commutative / Associative / Idempotent"| SEC["Identical Converged State (Add-Wins)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/distributed-crdt-state-op/poc.py
python3 -W error -m unittest discover -s Reports/distributed-crdt-state-op -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Cumulative Replication Bandwidth (5-Replica OR-Set Cluster)

| Total Updates | Full-State CvRDT (KiB) | Delta-State CRDT (KiB) | Op-Based CmRDT (KiB) |
| :--- | ---: | ---: | ---: |
| 20 ops | 14.22 | **2.44** | 3.06 |
| 60 ops | 86.14 | **6.86** | 9.15 |
| 120 ops | 340.88 | **15.41** | 19.39 |
| 200 ops | 838.59 | **26.48** | 32.93 |

All three variants run side by side and end with the same elements. Sizes are compact JSON; the operation messages are a little larger than the deltas because they spell out the operation name.

![CRDT Sync Bandwidth](charts/crdt_sync_bandwidth.svg)

### 3.2 Epidemic Gossip Convergence Rounds vs. Cluster Size

| Cluster Size | Avg Rounds to Full SEC |
| :--- | ---: |
| 4 Replicas | 2.47 |
| 8 Replicas | 3.73 |
| 16 Replicas | 4.40 |
| 32 Replicas | 5.07 |

![CRDT Convergence Rounds](charts/crdt_convergence_rounds.svg)
