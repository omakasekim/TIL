# IC3 / PDR (Property-Directed Reachability) Symbolic Model Checking

> **Level:** PhD Year 3

## 1. Technical Overview

IC3 (Incremental Construction of Inductive Clauses for Indubitable Correctness), also known as **PDR (Property-Directed Reachability)**, proves unbounded safety properties $P$ of finite-state transition systems without unrolling the transition relation like Bounded Model Checking (BMC):

- **Monotone Trace Frames:** Maintains a sequence of CNF over-approximations $F_0, F_1, \dots, F_k$ satisfying $F_0 = \mathrm{Init}$, $F_i \Rightarrow F_{i+1}$, $F_i \land T \Rightarrow F'_{i+1}$, and $F_i \Rightarrow P$.
- **Backward CTI Blocking & Generalization:** Queries $F_k \land T \land \neg P'$ via incremental DPLL SAT solving to find Counterexamples-to-Induction (CTIs). Each CTI cube $c$ is recursively blocked using relative induction ($F_{i-1} \land \neg c \land T \models \neg c'$) and generalized by dropping redundant literals to strengthen frames $F_1 \dots F_i$.
- **Fixed-Point Convergence:** Propagates learned clauses forward across frames; as soon as $F_i = F_{i+1}$ for some $i$, $F_i$ is an **inductive invariant** proving $P$ for all unbounded execution depths.

```mermaid
flowchart LR
    Q["Query F_k & T & ~P'"] --> SAT{"CTI Cube c Found?"}
    SAT -- "Yes" --> BLK["Relative Induction F_{i-1} & ~c & T => ~c'"]
    BLK -- "UNSAT" --> GEN["Generalize & Learn Clause ~c in F_1..F_i"]
    BLK -- "SAT (Predecessor)" --> Q2["Push Predecessor to Frame i-1"]
    SAT -- "No" --> PROP["Open F_{k+1} & Propagate Clauses"]
    PROP --> FP{"F_i == F_{i+1}?"}
    FP -- "Yes" --> SAFE["Inductive Invariant Found (SAFE)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/verification-ic3-pdr-property-directed-reachability/poc.py
python3 -W error -m unittest discover -s Reports/verification-ic3-pdr-property-directed-reachability -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 One-Hot Token Ring Mutual Exclusion ($P: \neg x_1 \lor \neg x_2$, Non-Inductive Property)

| Ring Width ($n$ bits) | Explicit State Space ($2^n$) | Frames to Fixed Point | Learned Clauses | DPLL SAT Calls | Elapsed Time (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `n = 3` | 8 | 4 | **4** | 44 | `0.191` |
| `n = 4` | 16 | 4 | **5** | 63 | `0.233` |
| `n = 5` | 32 | 4 | **6** | 86 | `0.393` |
| `n = 6` | 64 | 4 | **7** | 113 | `0.652` |

### 3.2 Buggy Shift-Register Refutation (`n = 4`)

- **Result:** `safe = False`, **counterexample depth = 1** (`2` SAT calls), immediately refuting the unsafe transition system.

![IC3 Clauses vs States](charts/ic3_clauses_vs_states.svg)

![IC3 SAT Calls](charts/ic3_sat_calls.svg)
