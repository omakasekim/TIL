# Byzantine Quorum Systems: Dissemination Quorums ($3f+1$) vs. Masking Quorums ($4f+1$)

> **Level:** PhD Year 1

## 1. Technical Overview

**Byzantine Quorum Systems** (Malkhi & Reiter) generalize crash-fault majority quorums to tolerate up to $f$ arbitrary/malicious replicas that can forge timestamps and corrupt state values:

- **Dissemination Quorum System ($n = 3f + 1, |Q| = 2f + 1$):** Guarantees every pair of read/write quorums intersects in at least $f + 1$ replicas (at least 1 honest replica). When values are **self-verifying** (authenticated via HMAC/digital signatures), the reader discards forged responses and recovers the latest valid write. Without signatures, a single Byzantine replica in the read quorum can forge a higher timestamp and corrupt the read.
- **Masking Quorum System ($n = 4f + 1, |Q| = 3f + 1$):** Guarantees every quorum intersection contains at least $2f + 1$ replicas (at least $f + 1$ honest replicas). Even **without cryptographic signatures**, accepting only values echoed by at least $f + 1$ replicas in the read quorum completely masks all $f$ Byzantine liars.

```mermaid
flowchart LR
    W["Write(ts, val) to Quorum Q_w"] --> Inter{"Intersection Q_w ∩ Q_r"}
    Inter -->|"Dissemination: >= f+1 nodes (>= 1 honest)"| Sig["Requires Signatures to Reject Forged ts"]
    Inter -->|"Masking: >= 2f+1 nodes (>= f+1 honest)"| Unsig["Unsigned Majority Filter (>= f+1 matching replies)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/distributed-state-machine-byzantine-quorum/poc.py
python3 -W error -m unittest discover -s Reports/distributed-state-machine-byzantine-quorum -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Read Integrity Under $f = 3$ Byzantine Timestamp Forgery Attack (50 Trials)

| Quorum Configuration | Valid Read Integrity (%) |
| :--- | ---: |
| **Dissemination (Unsigned)** | 2.0% (Compromised) |
| **Dissemination (Signed / HMAC)** | **100.0%** |
| **Masking (Unsigned)** | **100.0%** |

### 3.2 Quorum Size & Intersection Scaling ($f = 1 \dots 5$)

| Faults `f` | Dissemination `(n, |Q|, |Q1 ∩ Q2|)` | Masking `(n, |Q|, |Q1 ∩ Q2|)` |
| :--- | :---: | :---: |
| `f = 1` | `(4, 3, 2)` | `(5, 4, 3)` |
| `f = 2` | `(7, 5, 3)` | `(9, 7, 5)` |
| `f = 3` | `(10, 7, 4)` | `(13, 10, 7)` |
| `f = 4` | `(13, 9, 5)` | `(17, 13, 9)` |
| `f = 5` | `(16, 11, 6)` | `(21, 16, 11)` |

![Quorum Byzantine Integrity](charts/quorum_byzantine_integrity.svg)

![Quorum Size Scaling](charts/quorum_size_scaling.svg)
