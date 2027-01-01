# Formal Filesystem Crash Refinement: Crash-Hoare Verification & WAL Recovery

> **Level:** PhD Year 5

## 1. Technical Overview

Storage stacks buffer writes in volatile DRAM and disk write-back caches that reorder block writes arbitrarily before a power failure. **Formal Crash Refinement** (as in FSCQ / Crash-Hoare Logic) proves that for every reachable post-crash disk image $d_{\text{crash}}$ across all $2^k$ subsets of unflushed writes between `fsync` barriers, running the recovery procedure $\text{recover}(d_{\text{crash}})$ refines either the pre-transaction or post-transaction abstract specification:

$$\forall d_{\text{crash}} \in \text{CrashSubsets}(d),\quad \text{Abs}(\text{recover}(d_{\text{crash}})) \in \{S_{\text{old}}, S_{\text{new}}\}$$

- **Unordered Disk Cache Model:** Between `flush_barrier()` epochs, any subset of pending writes may reach durable storage on power loss.
- **Naive In-Place Filesystem:** Updates data blocks directly without write-ahead logging, producing $2^k - 2$ torn states that violate all-or-nothing atomicity.
- **WAL-Refined Filesystem:** Enforces a 4-barrier protocol (log entries $\to$ barrier $\to$ checksummed commit record $\to$ barrier $\to$ checkpoint to home blocks $\to$ barrier $\to$ truncate commit $\to$ barrier) with idempotent `recover()` replay, verified for both single-crash refinement and double-crash idempotence.

```mermaid
flowchart LR
    TX["Multi-Block Tx (S_old -> S_new)"] --> P1["1. Write WAL Log + Barrier"]
    P1 --> P2["2. Write Checksummed Commit + Barrier"]
    P2 --> P3["3. Checkpoint to Home Blocks + Barrier"]
    P3 --> P4["4. Clear Commit Record + Barrier"]
    P1 -.->|2^k Crash Subsets| CHK["Exhaustive Crash Model Checker"]
    P2 -.->|Crash Subsets| CHK
    P3 -.->|2^k Crash Subsets| CHK
    CHK --> VER["Verify Abs(recover(d)) in {S_old, S_new} & Double-Crash Idempotence"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/systems-formal-filesystem-crash-refinement/poc.py
python3 -W error -m unittest discover -s Reports/systems-formal-filesystem-crash-refinement -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Exhaustive Crash-State Refinement Verification

| Tx Size (Blocks) | Naive Crash States | Naive Violations | WAL Crash States Checked | WAL Refinement Violations | Crash-During-Recovery States Checked | WAL Double-Crash Violations | WAL Barriers | Verify Time (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `2 blks` | 4 | `2` | 12 | `0` | 20 | `0` | 4 | `0.27` |
| `4 blks` | 16 | `14` | 36 | `0` | 116 | `0` | 4 | `0.94` |
| `6 blks` | 64 | `62` | 132 | `0` | 860 | `0` | 4 | `6.47` |
| `8 blks` | 256 | `254` | 516 | `0` | 7,076 | `0` | 4 | `57.79` |

- **Zero Refinement Violations:** Across `516` exhaustively enumerated post-crash disk images for an 8-block transaction, plus the `7,076` images a second crash can leave at any point of the recovery itself, `WALRefinedFS` exhibits `0` atomicity violations and `0` double-crash violations, whereas `NaiveInPlaceFS` fails on `254 / 256` (`99.2%`) of crash states.

![Crash Refinement Violations](charts/crash_refinement_violations.svg)

![Exhaustive Crash State Space](charts/crash_state_exploration.svg)
