# DAG-Based BFT Consensus (Narwhal Mempool + Bullshark Ordering)

> **Level:** PhD Year 2

## 1. Technical Overview

**Narwhal & Bullshark** decouple high-throughput transaction dissemination from Byzantine Fault Tolerant (BFT) ordering across $n = 3f + 1$ validators:

- **Narwhal Certified DAG Layer:** In every round $r$, each validator broadcasts a DAG vertex containing a batch of transactions and at least $2f + 1$ parent certificates from round $r - 1$. Quorum intersection guarantees data availability and causal consistency across all honest validators.
- **Bullshark Zero-Overhead Ordering:** Adds **zero** extra consensus messages on top of the Narwhal DAG. Even rounds $r = 2, 4, 6, \dots$ designate a deterministic leader anchor vertex $A_r$; if at least $f + 1$ vertices in round $r + 1$ causally reference $A_r$, the anchor commits and recursively orders its entire uncommitted causal cone (including any skipped earlier anchors reachable via causal paths) in canonical `(round, author)` order.

```mermaid
flowchart TD
    Tx["Validator Transaction Batches"] --> DAG["Narwhal DAG: Vertices with >= 2f+1 Round r-1 Parents"]
    DAG --> Anchor["Even Round r: Deterministic Anchor Vertex A_r"]
    Anchor --> Vote{"Round r+1 has >= f+1 Edges to A_r?"}
    Vote -->|"Yes"| Commit["Commit A_r + Uncommitted Reachable Earlier Anchors"]
    Vote -->|"No (Silent/Slow Anchor)"| Skip["Skip & Recover via Future Causal Path"]
    Commit --> Order["Deterministic Topological Causal Cone -> Identical Ledger"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/distributed-dag-bft-narwhal-bullshark/poc.py
python3 -W error -m unittest discover -s Reports/distributed-dag-bft-narwhal-bullshark -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Fault-Free vs $f$-Byzantine-Silent Execution (20 DAG Rounds, 500 Tx / Vertex)

| Validators ($n, f$) | Fault-Free Tx/Round | $f$-Byzantine Tx/Round | Fault-Free Avg Latency (Rounds) | $f$-Byzantine Avg Latency (Rounds) | Fault-Free Committed Vertices | Safety Verified |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: |
| $n=4, f=1$ | 1825.0 | 1375.0 | 2.29 | 2.62 | 73 | True |
| $n=7, f=2$ | 3175.0 | 2275.0 | 2.38 | 2.97 | 127 | True |
| $n=10, f=3$ | 4525.0 | 2125.0 | 2.41 | 2.36 | 181 | True |
| $n=13, f=4$ | 5875.0 | 3625.0 | 2.44 | 2.39 | 235 | True |

The drop at $n=10$ in the $f$-Byzantine column comes from the short run: the anchors of rounds 14, 16 and 18 all fall on silent validators, so nothing after round 12 is committed yet, and the average latency covers committed vertices only. Over 2,000 rounds the same simulation commits 1,497 / 2,495 / 3,486 / 4,482 tx per round for $n = 4 / 7 / 10 / 13$, which grows linearly, with an average latency of 2.67 / 3.15 / 3.55 / 3.91 rounds.

![Bullshark Throughput Scaling](charts/bullshark_throughput_scaling.svg)

![Bullshark Commit Latency](charts/bullshark_commit_latency.svg)
