# Concolic Execution & Path-Explosion Mitigation (DFS vs. Generational SAGE Search)

> **Level:** PhD Year 4

## 1. Technical Overview

Symbolic and concolic execution systematically explore program paths by recording branch predicates along concrete executions and inverting them with a constraint solver. However, sequential branches form **diamond structures** that induce up to $2^n$ redundant path prefixes before reaching deep vulnerability guards:

- **Concolic Execution & Linear Integer Solver:** Executes a target program concretely while collecting symbolic linear path constraints ($a x + b y + c \mathrel{\text{op}} 0$ for $\text{op} \in \{=, \neq, \le, >\}$). A pure-Python integer linear solver combines equality substitution with interval bound tightening to synthesize concrete inputs for negated path prefixes.
- **Diamond Path-Explosion Benchmark:** Combines an 8-stage diamond prefix with identical post-state ($2^8 = 256$ arm combinations; the eight branches test only $x$ and $y$, four thresholds each, so $5 \times 5 = 25$ of them are feasible) followed by 3 tight linear magic-value guards (`x + y == 42`, `x - 2*y == -15`, `x > 20`) protecting `BUG_REACHED` at $(x, y) = (23, 19)$.
- **SAGE-Style Generational Search with Subsumption:** Contrasts random fuzzing and naive DFS concolic search against a coverage-guided generational search that skips already-covered branch arms and subsumes irrelevant diamond-prefix constraints when solving deeper guard predicates.

```mermaid
flowchart LR
    A["Seed Input (x, y)"] --> B["Concrete + Symbolic Trace"]
    B --> C["Filter Uncovered Branch Arms"]
    C --> D["Diamond Prefix Subsumption"]
    D --> E["Linear Integer Constraint Solver"]
    E --> F["Prioritized Generational Worklist"]
    F --> B
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/verification-concolic-colic-path-explosion/poc.py
python3 -W error -m unittest discover -s Reports/verification-concolic-colic-path-explosion -v
```

---

## 3. Benchmark Results & Visual Analysis

Measured with an execution budget of 40 runs across 23 total branch targets (16 diamond arms + 6 guard arms + `BUG_REACHED`). At most 22 can be covered: once the two equality guards hold, $x = 23$, so the false arm of `x > 20` is infeasible:

| Strategy | Final Branches Covered | Executions to `BUG_REACHED` | Runtime (ms) | Reached Deep Bug? |
| :--- | ---: | ---: | ---: | :---: |
| Random Fuzzing | 17 / 23 | — (exhausted budget) | 0.30 | No |
| Naive DFS Concolic | 19 / 23 | 14 | 0.45 | Yes |
| **SAGE Generational + Subsumption** | **19 / 23** | **3** | **0.09** | **Yes** |

Random fuzzing hits the shallow diamond arms quickly but fails to satisfy the tight linear equality guards (`x + y == 42` and `x - 2*y == -15`) within 40 runs. Naive DFS spends 14 executions unwinding diamond prefixes, while SAGE generational search with subsumption isolates the deep guards and reaches `BUG_REACHED` in just **3 executions** (**4.67x** fewer runs and **5.0x** lower runtime than DFS).

![Concolic Coverage Curve](charts/concolic_coverage_curve.svg)

![Concolic Bug Discovery](charts/concolic_bug_discovery.svg)
