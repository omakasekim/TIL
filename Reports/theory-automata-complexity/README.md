# Theory of Computation: Hopcroft DFA Minimization & 2-SAT vs. 3-SAT

> **Level:** Undergraduate Year 3 (Computer Science)

## Overview

Formal language minimization and boolean satisfiability sit at the core of theoretical computer science. This module implements Hopcroft's $O(N \log N)$ partition-refinement algorithm for DFA minimization (verifying exact language equivalence on binary divisibility-by-3 automata) and contrasts linear-time 2-SAT solving via Tarjan's Strongly Connected Components ($O(V + E)$) against NP-complete 3-SAT solved with DPLL backtracking and unit propagation near the phase transition ($m/n \approx 4.26$).

## Architecture

```mermaid
flowchart LR
    subgraph Automata["DFA Minimization"]
        Raw["Redundant DFA (15 States)"] --> Hopcroft["Hopcroft Partition Refinement"]
        Hopcroft --> Min["Minimal Unique DFA (3 States)"]
    end
    subgraph Complexity["P vs. NP-Complete SAT"]
        TwoSAT["2-SAT CNF"] --> Tarjan["Implication Graph + Tarjan SCC O(V+E)"]
        ThreeSAT["3-SAT CNF (m/n=4.26)"] --> DPLL["DPLL Unit Propagation + Backtracking"]
    end
```

## Measured Benchmarks

Run `python3 poc.py` to reproduce the exact metrics and regenerate the charts.

### Hopcroft DFA Minimization

| Metric | Value |
|---|---:|
| States Before Minimization | 15 |
| States After Hopcroft Minimization | 3 |
| Exact Equivalence Verified (`x = 1..99`) | 100% |

### 2-SAT (Tarjan SCC) vs. 3-SAT (DPLL) Scaling

Means over 40 random formulas per size:

| Variables ($n$) | 2-SAT Tarjan Time (ms) | 3-SAT DPLL Time (ms) | Ratio (3-SAT / 2-SAT) | 3-SAT Search Nodes |
|---:|---:|---:|---:|---:|
| 12 | 0.021 | 0.104 | 5.0x | 11.2 |
| 18 | 0.027 | 0.312 | 11.6x | 20.2 |
| 24 | 0.037 | 0.805 | 21.8x | 33.5 |
| 30 | 0.047 | 1.425 | 30.3x | 45.6 |

## Visualizations

![Hopcroft DFA Minimization](charts/automata_state_minimization.svg)

![P vs. NP-Complete Scaling: 2-SAT vs. 3-SAT](charts/sat_2sat_vs_3sat_scaling.svg)

## Key Takeaways

- **Hopcroft's Algorithm** collapses 5x cloned equivalence classes (`15` states) down to the unique Myhill-Nerode minimal 3-state DFA (states that cannot be reached are dropped first) while preserving exact acceptance across all inputs.
- **2-SAT** scales linearly in $O(V + E)$ via implication-graph SCCs (`0.021 ms -> 0.047 ms`), whereas the **3-SAT** search tree at the critical clause ratio grows from `11.2` to `45.6` nodes and its time by `13.7x` for `2.5x` the variables. DPLL is exponential in the worst case; four small sizes do not prove the rate.

## Verification

```bash
python3 Reports/theory-automata-complexity/poc.py
python3 -m unittest discover -s Reports/theory-automata-complexity -p "test_*.py"
```
