# SMT Theory Solver: Exact Rational Simplex for QF_LRA (Dutertre-de Moura)

> **Level:** PhD Year 1

## 1. Technical Overview

SMT solvers decide **Quantifier-Free Linear Real Arithmetic (`QF_LRA`)** using the **Dutertre-de Moura General Simplex** algorithm over arbitrary-precision rationals ($\mathbb{Q}$ via `fractions.Fraction`), avoiding floating-point soundness bugs:

- **Tableau Representation:** Each linear constraint $\sum_j a_{ij} x_j \in [l_i, u_i]$ introduces a basic slack variable $s_i = \sum_j a_{ij} x_j$. Non-basic variables are maintained within their bounds $[l_j, u_j]$, and updating a non-basic variable propagates incrementally to all basic variables.
- **Pivoting & Termination:** Whenever a basic variable $x_i$ violates its lower or upper bound, the solver finds a non-basic variable $x_j$ with slack in the required sign direction and pivots $x_i \leftrightarrow x_j$. **Bland's Rule** (selecting the smallest variable index) guarantees termination without cycling, while the **Max-Violation Heuristic** reduces average pivot count on satisfiable systems.
- **Exact UNSAT Certificate:** If no non-basic variable can repair a violated basic row, the row itself constitutes an exact rational Farkas lemma conflict proving infeasibility.

```mermaid
flowchart LR
    Cons["Linear Constraints over Q"] --> Tab["Build Tableau (Basic Slacks + Bounds)"]
    Tab --> Scan["Scan Basic Variables for Bound Violation"]
    Scan -->|"All Within Bounds"| SAT["SAT + Verified Rational Model"]
    Scan -->|"Violation Found"| Pivot["Find Suitable Non-Basic Variable"]
    Pivot -->|"Found"| Update["Pivot & Update Tableau"]
    Update --> Scan
    Pivot -->|"None Exists"| UNSAT["UNSAT + Exact Conflict Row"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/smt-simplex-linear-real-arithmetic/poc.py
python3 -W error -m unittest discover -s Reports/smt-simplex-linear-real-arithmetic -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Average Simplex Pivots Across Random Sparse LRA Systems (10 trials each)

| System Size (Vars / Constraints) | Bland's Rule (SAT Avg Pivots) | Max-Violation Heuristic (SAT Avg Pivots) | Bland's Rule (UNSAT Avg Pivots) |
| :--- | ---: | ---: | ---: |
| `6v / 12c` | 6.4 | **4.7** | 10.0 |
| `10v / 20c` | 11.3 | **9.8** | 20.2 |
| `14v / 28c` | 15.5 | **11.5** | 34.7 |
| `18v / 36c` | 33.6 | **19.8** | 45.3 |

On `18v / 36c` satisfiable systems, the Max-Violation heuristic cuts average pivots by **41.1%** (33.6 down to 19.8) while every SAT model and UNSAT conflict row is verified with exact rational arithmetic.

![LRA Simplex Pivots](charts/lra_simplex_pivots.svg)

![LRA UNSAT Pivots](charts/lra_unsat_pivots.svg)
