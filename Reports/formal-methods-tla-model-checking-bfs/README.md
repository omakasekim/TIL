# Formal Methods: TLA+ Explicit-State Model Checking (BFS & Symmetry Reduction)

> **Level:** Master's Year 2

## 1. Technical Overview

Unit tests and stress benchmarks explore only a tiny fraction of possible thread interleavings in concurrent and distributed protocols, frequently missing subtle race conditions. **Explicit-State Model Checking** (as implemented in TLA+/TLC) exhaustively explores the reachable state graph of a formal specification via **Breadth-First Search (BFS)**:

1. **Shortest Counterexample Discovery:** Because BFS explores states in increasing distance from `INIT`, the first state violating a safety invariant (e.g., `MutualExclusion`) yields the **mathematically shortest counterexample trace** via parent pointers.
2. **Exhaustive Safety Verification:** When the BFS queue empties with zero invariant violations, the safety property is proven to hold across **100% of reachable interleavings** (e.g., Peterson's 2-process mutex). The same pass counts reachable states with no successor, which are deadlocks.
3. **Symmetry Reduction:** In protocols with $P$ identical processes, permuting process IDs produces isomorphic states. Canonicalizing each state by sorting the process-state tuple collapses the reachable state space by up to $P!$, mitigating state-space explosion.

```mermaid
flowchart LR
    Init["Initial State (INIT)"] --> BFS["BFS Frontier Queue + Visited Fingerprints"]
    BFS --> Canon["Optional Symmetry Canonicalization (sort PIDs)"]
    Canon --> Inv{"Safety Invariant Holds?"}
    Inv -->|"No"| Trace["Reconstruct Shortest Counterexample Trace"]
    Inv -->|"Yes"| Next["Expand All Next-State Actions"]
    Next --> BFS
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements a TLC-style `bfs_model_check` engine with shortest counterexample reconstruction and optional symmetry canonicalization. Model-checks (1) a broken flag-only mutex (finds 4-step `MutualExclusion` counterexample), (2) Peterson's 2-process mutex (exhaustively verifies all 20 reachable states / 34 transitions, no deadlock), and (3) an $N$-process spinlock protocol comparing Full BFS vs. Symmetry Reduction for $P \in \{2, 3, 4, 5\}$.
- [`test_poc.py`](test_poc.py): Verifies exact 4-step counterexample discovery on the broken mutex, exhaustive verification of Peterson's algorithm, and `> 10×` state-space collapse via symmetry reduction at $P = 5$.

```bash
uv run --python 3.12 python -W error Reports/formal-methods-tla-model-checking-bfs/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/formal-methods-tla-model-checking-bfs -v
```

---

## 3. Benchmark Results & Visual Analysis

### Protocol Verification Outcomes

| Protocol | `MutualExclusion` Holds | States Explored | Transitions | Counterexample Length |
| :--- | :--- | ---: | ---: | ---: |
| Broken Flag-Only Mutex | **False (Bug Found)** | 9 | — | **4 steps** (`P0` & `P1` both in CS) |
| **Peterson's 2-Process Mutex** | **True (Verified)** | **20** | **34** | 0 |

Shortest counterexample discovered for Broken Flag-Only Mutex:
`INIT -> P0_check_f1_false -> P1_check_f0_false -> P0_set_flag_and_enter_CS -> P1_set_flag_and_enter_CS` (both PCs reach `3`).

### Symmetry Reduction on $N$-Process Mutual Exclusion

| Processes ($P$) | Full Explicit BFS States | Symmetry-Reduced States | State-Space Reduction |
| :--- | ---: | ---: | ---: |
| `P=2` | 12 | **7** | **1.71×** |
| `P=3` | 32 | **10** | **3.20×** |
| `P=4` | 80 | **13** | **6.15×** |
| `P=5` | 192 | **16** | **12.00×** |

![TLA+ Symmetry Reduction](charts/tla_symmetry_reduction.svg)

![TLA+ Model Checking Outcomes](charts/tla_verification_summary.svg)
