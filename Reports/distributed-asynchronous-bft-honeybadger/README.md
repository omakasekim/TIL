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

### 3.1 HoneyBadgerBFT ACS Performance: Benign vs $f$-Byzantine Adversarial Split ($B = 200$)

| Network ($n, f$) | Benign Accepted | Split Accepted | Benign RBC Msgs | Split ABA Msgs | Benign Avg ABA Rounds | Split Avg / Max ABA Rounds |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: |
| $n=4, f=1$ | 4 | 3 | 144 | 144 | 1.25 | 1.00 / 1 |
| $n=7, f=2$ | 7 | 5 | 735 | 1470 | 1.57 | 2.00 / 5 |
| $n=10, f=3$ | 10 | 7 | 2100 | 3360 | 1.70 | 1.60 / 3 |
| $n=13, f=4$ | 13 | 9 | 4563 | 7371 | 1.69 | 1.62 / 3 |

![HoneyBadger ABA Convergence](charts/honeybadger_aba_convergence.svg)

![HoneyBadger Message Complexity](charts/honeybadger_msg_complexity.svg)
