# Byzantine Fault Tolerance: PBFT ($O(n^2)$) vs. HotStuff ($O(n)$) Consensus

> **Level:** PhD Year 1

## 1. Technical Overview

Byzantine Fault Tolerant (BFT) State Machine Replication tolerates up to $f$ arbitrary/malicious replicas out of $n = 3f + 1$ total replicas by requiring overlapping quorums of size $2f + 1$:

- **PBFT (Practical BFT):** Achieves 2-round commit latency via all-to-all `Prepare` and `Commit` broadcasts, resulting in $O(n^2)$ message complexity per committed block (and $O(n^3)$ under naive view-change).
- **HotStuff (Linear BFT):** Routes all votes through the leader in a star topology across 3 phases (`Prepare`, `Pre-Commit`, `Commit`) plus `Decide`, aggregating $2f + 1$ votes into a compact threshold **Quorum Certificate (QC)**. This reduces normal-case and view-change message complexity from $O(n^2)$ to linear $O(n)$.
- **Safety Under Equivocation:** When a Byzantine leader sends conflicting proposals to honest replicas, neither protocol can assemble two conflicting $2f + 1$ quorums. In the simulation the honest replicas split evenly: with silent Byzantine replicas no block commits in that view, and if they vote for both blocks at most one commits. An honest leader then commits cleanly.

```mermaid
flowchart LR
    subgraph PBFT ["PBFT (All-to-All O(n^2))"]
        P1["Pre-Prepare (n-1)"] --> P2["Prepare All-to-All O(n^2)"]
        P2 --> P3["Commit All-to-All O(n^2)"]
    end
    subgraph HotStuff ["HotStuff (Star + Threshold QC O(n))"]
        H1["Prepare + QC O(n)"] --> H2["Pre-Commit + QC O(n)"]
        H2 --> H3["Commit + Decide O(n)"]
    end
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/byzantine-fault-tolerance-pbft-hotstuff/poc.py
python3 -W error -m unittest discover -s Reports/byzantine-fault-tolerance-pbft-hotstuff -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Message Complexity per Committed Block ($n = 3f + 1$, $f$ Faulty Replicas)

| Cluster Size | PBFT Messages `O(n^2)` | HotStuff Messages `O(n)` | HotStuff Reduction Factor |
| :--- | ---: | ---: | ---: |
| `n = 4 (f = 1)` | 21 | **18** | `1.17x` |
| `n = 7 (f = 2)` | 66 | **36** | `1.83x` |
| `n = 10 (f = 3)` | 135 | **54** | `2.50x` |
| `n = 16 (f = 5)` | 345 | **90** | `3.83x` |
| `n = 22 (f = 7)` | 651 | **126** | `5.17x` |
| `n = 31 (f = 10)` | 1,290 | **180** | **`7.17x`** |

### 3.2 Byzantine Leader Equivocation & View-Change (`n = 10, f = 3`)

- **Equivocation blocked (0 conflicting commits):** Both PBFT and HotStuff preserved safety, also when the Byzantine replicas vote for both blocks.
- **Liveness recovery on view-change:** Both committed cleanly under the new honest leader, requiring **70 total messages** in HotStuff vs. **205 messages** in PBFT (**2.93x** fewer). These are the messages of the two views; the view-change messages between them are not modeled.

![PBFT vs HotStuff Messages](charts/pbft_vs_hotstuff_messages.svg)

![HotStuff Reduction Factor](charts/hotstuff_reduction_factor.svg)
