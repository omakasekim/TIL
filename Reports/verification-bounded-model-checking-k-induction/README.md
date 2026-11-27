# Bounded Model Checking (BMC) & $k$-Induction with DPLL SAT

> **Level:** PhD Year 2

## 1. Technical Overview

Symbolic model checking verifies temporal safety properties $P(s)$ of hardware and protocol state machines $(I(s_0), T(s_i, s_{i+1}))$ by translating unrolled transitions into propositional CNF via Tseitin encoding and invoking a **DPLL SAT solver** (unit propagation + MOM branching):

- **Bounded Model Checking (BMC):** Checks satisfiability of $I(s_0) \land \bigwedge_{i=0}^{k-1} T(s_i, s_{i+1}) \land \neg P(s_k)$. A SAT assignment yields the exact shortest counterexample trace of depth $k$.
- **$k$-Induction (Unbounded Proof):** Many safe systems (such as an $L$-stage shift-register pipeline) are **not 1-inductive** because unreachable states violate the 1-step inductive hypothesis. $k$-Induction strengthens the inductive step to $\bigwedge_{i=0}^{k-1} (P(s_i) \land T(s_i, s_{i+1})) \land \neg P(s_k)$; once UNSAT alongside an UNSAT base case, safety is proved for **all** $t \ge 0$ (succeeding at exact depth $k = L$).

```mermaid
flowchart TD
    Sys["Transition System (Init I, Trans T, Safety P)"] --> Base["Base Case (BMC): I(s0) & T^{k-1} & !P(s_{k-1})"]
    Base -->|"SAT"| CEX["Counterexample Found at Depth k-1"]
    Base -->|"UNSAT"| Step["Inductive Step: P(s0..s_{k-1}) & T^k & !P(s_k)"]
    Step -->|"UNSAT"| Proved["PROVED Safe for ALL t >= 0!"]
    Step -->|"SAT (Spurious)"| Inc["Increment k <- k + 1"]
    Inc --> Base
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/verification-bounded-model-checking-k-induction/poc.py
python3 -W error -m unittest discover -s Reports/verification-bounded-model-checking-k-induction -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Safe $L$-Stage Pipeline ($k$-Induction Proof) vs Buggy Pipeline (BMC Counterexample)

| Pipeline Depth ($L$) | $k$-Ind Proof Depth ($k$) | $k$-Ind Clauses | $k$-Ind Propagations | $k$-Ind (ms) | BMC CEX Depth | BMC Clauses | BMC Propagations |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 2 | 23 | 15 | 0.030 | 2 | 18 | 12 |
| 4 | 4 | 146 | 87 | 0.120 | 4 | 95 | 60 |
| 6 | 6 | 465 | 263 | 0.214 | 6 | 280 | 168 |
| 8 | 8 | 1076 | 591 | 0.521 | 8 | 621 | 360 |
| 10 | 10 | 2075 | 1119 | 1.037 | 10 | 1166 | 660 |

![BMC and k-Induction Clauses](charts/bmc_kinduction_clauses.svg)

![DPLL Propagations](charts/bmc_vs_kinduction_decisions.svg)
