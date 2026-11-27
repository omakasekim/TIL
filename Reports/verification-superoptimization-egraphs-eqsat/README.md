# Superoptimization via E-Graphs & Equality Saturation

> **Level:** PhD Year 2

## 1. Technical Overview

Traditional compilers suffer from the **phase-ordering problem**: applying greedy strength reduction (`a * 2 -> a << 1`) to `(a * 2) / 2` destroys the algebraic cancellation opportunity `(a * 2) / 2 -> a`. **Equality Saturation** (popularized by `egg`) eliminates phase ordering by representing all equivalent expressions simultaneously in an **E-Graph**:

- **E-Graph & Congruence Closure (`rebuild`):** Maintains equivalence classes (e-classes) of e-nodes with Union-Find canonicalization, hashconsing, and worklist-driven congruence closure so merging `a == b` automatically merges `f(a) == f(b)`.
- **Non-Destructive E-Matching Saturation:** Repeatedly applies all algebraic and bitvector rewrite rules (commutativity, associativity, strength reduction, identity/zero/self-division rules) non-destructively, keeping both `a * 2` and `a << 1` in the same e-class.
- **Cost-Model Extraction:** Bottom-up fixed-point extraction selects the minimum-cycle AST (`div=14`, `mul=4`, `add/sub/shl=1`, `leaf=1`), reducing `(x * 2) / 2` from 21 cycles to 1 cycle (`x`).

```mermaid
flowchart LR
    AST["Input AST e.g. (x * 2) / 2"] --> Add["Hashcons Insert into E-Graph"]
    Add --> Ematch["E-Match All Rewrite Rules Simultaneously"]
    Ematch --> Union["Non-Destructive Union (Keep All Forms)"]
    Union --> Rebuild["Congruence Closure Rebuild"]
    Rebuild -->|"Not Saturated"| Ematch
    Rebuild -->|"Fixpoint / Budget"| Extract["Bottom-Up Min-Cost Extraction -> x (1 cycle)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/verification-superoptimization-egraphs-eqsat/poc.py
python3 -W error -m unittest discover -s Reports/verification-superoptimization-egraphs-eqsat -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Algebraic & Bitvector Superoptimization Benchmarks

| Workload | Original Cost | Extracted Cost | Reduction | E-Classes | E-Nodes | Extracted Optimal AST | Time (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- | ---: |
| W1: `(x * 2) / 2` | 21 | 1 | 95.2% | 571 | 1460 | `x` | 103.213 |
| W2: `x*2 + x*2` | 13 | 5 | 61.5% | 6 | 14 | `(shl (shl x 1) 1)` | 0.326 |
| W3: `((x*2)/2) + (y-y)` | 25 | 1 | 96.0% | 575 | 1458 | `x` | 103.853 |
| W4: `2*(x*2)/2 + z*1` | 33 | 5 | 84.8% | 572 | 1501 | `(add (shl x 1) z)` | 138.461 |

![E-Graph Cost Reduction](charts/eqsat_cost_reduction.svg)

![E-Graph Representation Size](charts/eqsat_egraph_growth.svg)
