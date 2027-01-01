# Program Synthesis: CEGIS & Observational-Equivalence SyGuS Enumeration

> **Level:** PhD Year 1

## 1. Technical Overview

**Syntax-Guided Synthesis (SyGuS)** automatically discovers a program $P$ in a formal grammar $G$ satisfying a semantic specification $\forall \vec{x}.\,\phi(\vec{x}, P(\vec{x}))$:

- **Counterexample-Guided Inductive Synthesis (CEGIS):** Alternates between an **Inductive Synthesizer** that finds a candidate AST matching a small finite set of input-output examples $E$, and a **Verification Oracle** that checks $P$ over the full specification domain and returns either `VERIFIED` or a concrete counterexample $\vec{x}^*$ to append to $E$.
- **Observational Equivalence (OE) Pruning:** During bottom-up enumeration by AST height, two distinct sub-expressions that evaluate to the exact same output vector on the current counterexample set $E$ are observationally indistinguishable. Pruning duplicate evaluation signatures collapses the combinatorial search space without sacrificing completeness.

```mermaid
flowchart LR
    E["Counterexample Set E"] --> Synth["Bottom-Up Synthesizer + OE Signature Pruning"]
    Synth -->|"Candidate AST P"| Ver["Full-Domain Verification Oracle"]
    Ver -->|"Counterexample x*"| E
    Ver -->|"No Counterexample"| Done["Verified Program P"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/program-synthesis-cegis-sygus/poc.py
python3 -W error -m unittest discover -s Reports/program-synthesis-cegis-sygus -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 SyGuS Synthesis Benchmarks: Naive Enumeration vs. OE-Pruned CEGIS

| Task | Verified Synthesized Program | CEGIS Rounds | Naive ASTs | OE-Pruned ASTs | Pruning Speedup |
| :--- | :--- | ---: | ---: | ---: | ---: |
| `abs_val` | `ite(x >= 0, x, (-x))` | 2 | 18 | **15** | `1.20x` |
| `max2` | `ite((x - y) >= 0, x, y)` | 3 | 376 | **91** | `4.13x` |
| `clear_lsb` | `((x - 1) & x)` | 4 | 267 | **102** | `2.62x` |
| `diff_nonneg` | `ite((x - y) >= 0, (x - y), 0)` | 3 | 4,510 | **207** | **`21.79x`** |

![CEGIS OE Pruning ASTs](charts/cegis_oe_pruning_asts.svg)

![CEGIS Rounds per Task](charts/cegis_rounds_per_task.svg)
