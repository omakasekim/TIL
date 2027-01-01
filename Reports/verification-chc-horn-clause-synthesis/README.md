# Constrained Horn Clauses (CHC) & ICE-Learning Invariant Synthesis

> **Level:** PhD Year 3

## 1. Technical Overview

Constrained Horn Clauses (CHCs) provide a logic-based intermediate representation for automated software verification, reducing safety proofs to solving three Horn rules for an unknown inductive invariant predicate $\mathrm{Inv}(x, y)$:

1. **Initiation (Fact):** $\mathrm{Init}(x, y) \Rightarrow \mathrm{Inv}(x, y)$
2. **Consecution (Inductive Rule):** $\mathrm{Inv}(x, y) \land \mathrm{Step}(x, y, x', y') \Rightarrow \mathrm{Inv}(x', y')$
3. **Safety (Query):** $\mathrm{Inv}(x, y) \land \mathrm{Bad}(x, y) \Rightarrow \bot$

This module implements an **ICE (Implication Counterexample) Teacher-Learner** CHC solver over octagonal linear predicates $a x + b y \le c$ ($a, b \in \{-1, 0, 1\}$):
- The **Teacher** checks all three CHC clauses against the current candidate invariant and returns either `SAFE` or a Positive (`+`), Negative (`-`), or Implication (`s -> s'`) counterexample.
- The **Learner** synthesizes a short conjunctive octagonal invariant consistent with all accumulated `(+, -, ->)` constraints: a greedy cover first, then the strongest octagon that fits the samples. When no octagon fits, a search of the reachable states separates `UNSAFE` (a bad state is reachable) from `UNKNOWN` (safe, but no octagon proves it).

```mermaid
flowchart LR
    L["ICE Learner (Octagonal Predicates)"] -- "Candidate Inv(x, y)" --> T["CHC Teacher (Init / Step / Query)"]
    T -- "Positive (+) / Negative (-) / Implication (s->s')" --> L
    T -- "All 3 Clauses Hold" --> SAFE["Verified Inductive Invariant"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/verification-chc-horn-clause-synthesis/poc.py
python3 -W error -m unittest discover -s Reports/verification-chc-horn-clause-synthesis -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 CHC ICE-Learning Synthesis Suite

| Benchmark | Status | ICE Rounds | Pos (`+`) | Neg (`-`) | Imp (`->`) | Synthesized Inductive Invariant | Time (ms) |
| :--- | :--- | ---: | ---: | ---: | ---: | :--- | ---: |
| `lockstep_eq` | **SAFE** | 13 | 1 | 1 | 10 | `x - y <= 0` | `3.231` |
| `sum_conservation` | **SAFE** | 6 | 1 | 3 | 1 | `-x - y <= -10 AND x + y <= 10` | `1.020` |
| `bounded_gap` | **SAFE** | 5 | 1 | 2 | 1 | `x - y <= -2` | `0.722` |
| `unsafe_overflow` | **UNSAFE** | 21 | 1 | 1 | 19 | `NONE (Counterexample reachable)` | `10.139` |

![CHC ICE Samples](charts/chc_ice_samples.svg)

![CHC Convergence Rounds](charts/chc_convergence_rounds.svg)
