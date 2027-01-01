# Asynchronous BFT Consensus (HoneyBadgerBFT: RBC + Common-Coin ABA + ACS)

> **Level:** PhD Year 2

## 1. Technical Overview

**HoneyBadgerBFT** is the first practical **asynchronous** atomic broadcast protocol for $n = 3f + 1$ nodes that makes **zero timing or synchrony assumptions** (circumventing the FLP impossibility theorem via cryptographic randomization):

- **Random-Subset Proposals & Bracha RBC:** Each node proposes a random subset of $B / n$ transactions from its mempool via Bracha Reliable Broadcast (`VAL` $\to$ `ECHO` $(2f+1)$ $\to$ `READY` $(f+1 / 2f+1)$), guaranteeing totality and agreement.
- **Asynchronous Binary Agreement (ABA) + Common Coin:** Runs `BVAL` $\to$ `AUX` amplification rounds paired with a threshold-PRF **Common Coin** to break worst-case adversarial split votes in expected $O(1)$ rounds.
- **Asynchronous Common Subset (ACS):** Runs $n$ parallel RBCs and $n$ ABAs. Once $n - f$ RBCs complete, honest nodes input `1` to completed instances and `0` to the rest, outputting the exact same committed batch at every honest validator.

```mermaid
flowchart TD
    Mem["Shared Mempool (Batch B)"] --> Sub["Each Node Proposes Random Subset (B/n txs)"]
    Sub --> RBC["n Parallel Bracha RBCs (VAL -> ECHO -> READY)"]
    RBC -->|"n - f RBCs Complete"| ABA["n Parallel ABAs (BVAL -> AUX -> Common Coin)"]
    ABA -->|"All n ABAs Decide"| Union["ACS Output: Union of Accepted Proposals (>= n-f)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/distributed-asynchronous-bft-honeybadger/poc.py
python3 -W error -m unittest discover -s Reports/distributed-asynchronous-bft-honeybadger -v
```

---

## 3. Benchmark Results & Visual Analysis

These are message and round counts from a simulation, not from a network. In the split case the $f$ Byzantine proposers deliver their broadcast late, so half of the honest nodes vote `1` and half vote `0` on them, and the Byzantine nodes vote for both values in every ABA. The coin is a public hash that stands in for the threshold signature, so it shows agreement but not unpredictability. Only messages sent by honest nodes are counted.

### 3.1 HoneyBadgerBFT ACS Performance: Benign vs $f$-Byzantine Adversarial Split ($B = 200$)

| Network ($n, f$) | Benign Accepted | Split Accepted | Benign RBC Msgs | Split ABA Msgs | Benign Avg ABA Rounds | Split Avg / Max ABA Rounds |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: |
| $n=4, f=1$ | 4 | 3 | 144 | 372 | 1.25 | 2.50 / 7 |
| $n=7, f=2$ | 7 | 6 | 735 | 1540 | 1.57 | 2.00 / 4 |
| $n=10, f=3$ | 10 | 8 | 2100 | 3990 | 1.70 | 1.80 / 3 |
| $n=13, f=4$ | 13 | 10 | 4563 | 9594 | 1.69 | 2.00 / 3 |

![HoneyBadger ABA Convergence](charts/honeybadger_aba_convergence.svg)

![HoneyBadger Message Complexity](charts/honeybadger_msg_complexity.svg)
