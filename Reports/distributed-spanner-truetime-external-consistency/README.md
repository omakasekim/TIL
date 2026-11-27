# Distributed Systems: Spanner TrueTime & External Consistency

> **Level:** Master's Year 2

## 1. Technical Overview

**External consistency** (strict serializability) requires that if transaction $T_2$ starts in real wall-clock time after transaction $T_1$ commits, then $T_1$'s commit timestamp must strictly precede $T_2$'s commit timestamp ($s_1 < s_2$), and any snapshot read at $s_2$ must observe $T_1$'s effects. Naive local physical clocks fail under clock skew across geographically distributed shards.

Google Spanner enforces global external consistency without a centralized timestamp oracle by combining GPS and atomic clocks into the **TrueTime API**:
1. **Bounded Uncertainty Interval:** `TT.now()` returns `[earliest, latest]` guaranteed to contain true wall-clock time $t_{\text{abs}}$ with half-width $\epsilon$ (typically 1–7 ms).
2. **Commit-Wait Protocol:** A write transaction chooses commit timestamp $s = \text{TT.now}().\text{latest}$ and delays releasing locks / acknowledging the client until `TT.after(s)` holds (i.e., `TT.now().earliest > s`), incurring an average wait of $2\epsilon$.
3. **Lock-Free Snapshot Reads:** Read-only transactions pick $t_{\text{read}} = \text{TT.now}().\text{latest}$ and read directly from the MVCC store at $t_{\text{read}}$ without acquiring locks or blocking writers.

```mermaid
flowchart LR
    T1["T1 on Shard A: s1 = TT.now().latest"] --> CW["Commit-Wait: wait until TT.now().earliest > s1 (~2*eps)"]
    CW --> Reply["Return Commit to Client"]
    Reply -->|"Real-Time Start"| T2["T2 on Shard B: s2 = TT.now().latest"]
    T2 --> Check["Guaranteed s1 < t_commit < t_start < s2"]
    Check --> MVCC["MVCC Snapshot Read at s2 Sees T1 (0 Violations)"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements a 5-shard TrueTime clock cluster (`TrueTimeNode`), an MVCC key-value store (`MVCCStore`) supporting lock-free snapshot reads, and a causal cross-shard transaction harness comparing naive local clocks against TrueTime Commit-Wait across $\epsilon \in \{1, 3, 5, 7, 10\}\text{ ms}$.
- [`test_poc.py`](test_poc.py): Verifies that naive local clocks suffer frequent linearizability violations while TrueTime Commit-Wait achieves 0 violations with $\approx 2\epsilon$ commit-wait latency, and validates lock-free MVCC snapshot reads.

```bash
uv run --python 3.12 python -W error Reports/distributed-spanner-truetime-external-consistency/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/distributed-spanner-truetime-external-consistency -v
```

---

## 3. Benchmark Results & Visual Analysis

| Clock Uncertainty ($\epsilon$) | Naive Local Clock Violations (/500) | Naive Violation Rate | TrueTime Violations (/500) | TrueTime Avg Commit-Wait (ms) | Theoretical $2\epsilon$ (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `1 ms` | 199 | 39.80% | **0** | 2.00 | 2.00 |
| `3 ms` | 252 | 50.40% | **0** | 6.00 | 6.00 |
| `5 ms` | 292 | 58.40% | **0** | 10.00 | 10.00 |
| `7 ms` | 311 | 62.20% | **0** | 14.00 | 14.00 |
| `10 ms` | 344 | 68.80% | **0** | 20.00 | 20.00 |

TrueTime Commit-Wait eliminates **100%** of cross-shard external-consistency violations across every uncertainty bound, demonstrating why tight hardware clock synchronization ($\epsilon \le 7\text{ ms}$) is directly convertible into lower global transaction commit latency.

![External Consistency Violations](charts/external_consistency_violations.svg)

![TrueTime Commit-Wait Latency](charts/truetime_commit_wait_latency.svg)
