# Automated Bug Finding: Random Fuzzing, Greybox Fuzzing & Concolic Execution

> **Level:** Master's Year 1

## 1. Technical Overview

Modern vulnerability discovery combines high-throughput fuzzing with constraint-solving program analysis:

- **Black-Box Random Fuzzing:** Samples inputs uniformly without observing internal control flow. Fails exponentially on tight equality guards (`x == 314`, `y - x == 42`).
- **Coverage-Guided Greybox Fuzzing (AFL-Style):** Instruments branch coverage and retains inputs that discover new branches in a mutation corpus. Effective for coarse guards, yet still stalls on multi-variable relational equalities (`2*z - y == 844`).
- **Concolic Execution (Dynamic Symbolic Execution):** Executes the program concretely while simultaneously collecting symbolic path constraints along the executed trace. Negating unexplored branch predicates and feeding them to an algebraic constraint solver generates exact inputs that reach deep magic-value crashes in `O(#branches)` runs.

```mermaid
flowchart LR
    Seed["Initial Input (0, 0, 0)"] --> Exec["Concrete Execution + Symbolic Path Trace"]
    Exec --> Neg["Negate Unexplored Branch Guard"]
    Neg --> Solve["Linear Constraint Solver"]
    Solve -->|"New Input"| Exec
    Exec -->|"All Guards Satisfied"| Bug["Deep Crash Triggered (314, 356, 600)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/security-fuzzing-symbolic-concolic/poc.py
python3 -W error -m unittest discover -s Reports/security-fuzzing-symbolic-concolic -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Branch Coverage (%) vs. Execution Budget (10 Total Branches)

| Technique | 10 Runs | 50 Runs | 200 Runs | 1,000 Runs | Executions to Crash |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Random Fuzzing | 30.0% | 30.0% | 30.0% | 30.0% | Not Found (>1,000) |
| Greybox Fuzzing | 30.0% | 30.0% | 30.0% | 30.0% | Not Found (>1,000) |
| **Concolic Execution** | **100.0%** | **100.0%** | **100.0%** | **100.0%** | **6** |

![Fuzzing Branch Coverage](charts/fuzz_branch_coverage.svg)

![Fuzzing Inputs to Bug](charts/fuzz_inputs_to_bug.svg)
