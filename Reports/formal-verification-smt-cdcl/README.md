# Formal Verification: CDCL SAT Solver, 1-UIP Clause Learning & RUP Proof Checking

> **Level:** PhD Year 1

## 1. Technical Overview

Modern SAT and SMT solvers solve industrially sized Boolean satisfiability instances by replacing chronological backtracking (DPLL) with **Conflict-Driven Clause Learning (CDCL)** and certifying unsatisfiability via independently checkable proof traces:

- **Implication Graph & 1-UIP Conflict Analysis:** Every propagated literal records its antecedent clause and decision level. On conflict, the solver resolves backward along the trail until exactly one literal at the current decision level remains (the **First Unique Implication Point**), producing an asserting learned clause.
- **Non-Chronological Backjumping & VSIDS:** Instead of flipping the most recent decision, the solver jumps directly to the second-highest decision level in the learned clause, while bumping and decaying literal activity scores (VSIDS) to focus search on active conflict cores.
- **RUP (Reverse Unit Propagation) Certificates:** Each learned clause is logically implied by unit propagation from the negated lemma over the clause database. An independent verifier checks every lemma up to the empty clause `[]`, certifying UNSAT without trusting the solver.

```mermaid
flowchart LR
    CNF["CNF Formula"] --> BCP["Unit Propagation (BCP)"]
    BCP -->|"No Conflict"| Pick["VSIDS Decision"]
    Pick --> BCP
    BCP -->|"Conflict at dl > 0"| UIP["1-UIP Conflict Analysis"]
    UIP --> Learn["Append Learned Clause + RUP Trace"]
    Learn --> Jump["Non-Chronological Backjump"]
    Jump --> BCP
    BCP -->|"Conflict at dl = 0"| UNSAT["UNSAT + Independent RUP Checker"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/formal-verification-smt-cdcl/poc.py
python3 -W error -m unittest discover -s Reports/formal-verification-smt-cdcl -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 DPLL vs. CDCL on Pigeonhole Principle `PHP(n+1, n)`

| Instance | Chronological DPLL Decisions | CDCL (1-UIP + VSIDS) Decisions | CDCL Conflicts | Learned Clauses | RUP Proof Verified |
| :--- | ---: | ---: | ---: | ---: | :---: |
| `PHP(4, 3)` | 8 | **7** | 8 | 8 | — |
| `PHP(5, 4)` | 51 | **34** | 35 | 35 | **Yes** |
| `PHP(6, 5)` | 374 | **167** | 164 | 164 | — |

On `PHP(6, 5)`, 1-UIP clause learning and non-chronological backjumping cut branching decisions by **55.3%** (374 down to 167), and the independent RUP verifier confirms every learned lemma on `PHP(5, 4)` up to the empty clause.

![CDCL vs DPLL Decisions](charts/cdcl_vs_dpll_decisions.svg)

![PHP(6,5) Decision Reduction](charts/php65_reduction.svg)
