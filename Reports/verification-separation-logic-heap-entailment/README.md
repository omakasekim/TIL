# Separation Logic: Symbolic Heap Entailment & Frame Inference

> **Level:** PhD Year 2

## 1. Technical Overview

**Separation Logic** enables modular, local reasoning about pointer-manipulating programs via the **separating conjunction** ($P * Q$, asserting disjoint heap domains) and the **Frame Rule** ($\{P\}\, C\, \{Q\} \implies \{P * F\}\, C\, \{Q * F\}$):

- **Symbolic Heap Fragment ($\Pi \mid \Sigma$):** Combines pure equalities/disequalities ($\Pi$: $x = y$, $x \neq y$, $\text{nil}$) with spatial atoms ($\Sigma$: points-to $x \mapsto y$ and inductive acyclic list segments $\text{ls}(x, y)$).
- **Congruence Closure & Unsatisfiability:** Canonicalizes symbolic heaps via Union-Find and detects contradictions ($x \neq x$, $\text{nil} \mapsto \_$, and separating-conjunction aliasing $x \mapsto a * x \mapsto b$).
- **Inductive Entailment & Frame Inference ($\Pi_1 \mid \Sigma_1 \vdash \Pi_2 \mid \Sigma_2 * ?F$):** Backtracking subtraction engine matching points-to cells, folding concrete chains into $\text{ls}(x, y)$ via the cons rule, composing $\text{ls}(x, m) * \text{ls}(m, y) \vdash \text{ls}(x, y)$ in $O(1)$ steps, and extracting the exact leftover frame $F$ (flagging non-empty frames as memory leaks under strict entailment).

```mermaid
flowchart TD
    In["Entailment Goal: Pi1 | Sigma1 |- Pi2 | Sigma2 * ?F"] --> Canon["Union-Find Canonicalization & Unsat Check"]
    Canon -->|"Alias / Nil Contradiction"| ExFalso["Valid (Ex Falso)"]
    Canon --> Pure["Verify Pure Obligations (eqs & implied neqs)"]
    Pure --> Match["Spatial Subtraction: Exact Match / Empty-ls / Cons-Fold / ls-Append"]
    Match -->|"RHS Empty"| Frame["Return Inferred Leftover Frame F"]
    Match -->|"No Derivation"| Fail["Entailment Rejected"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/verification-separation-logic-heap-entailment/poc.py
python3 -W error -m unittest discover -s Reports/verification-separation-logic-heap-entailment -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Concrete Chain Folding vs Symbolic List-Segment Append (3 Leftover Frame Cells)

| List Length ($k$) | Concrete Fold Steps | Inferred Frame Atoms | Fold Latency (ms) | Symbolic Append Steps | Append Latency (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| 2 | 4 | 3 | 0.0284 | 3 | 0.0100 |
| 4 | 6 | 3 | 0.0205 | 3 | 0.0065 |
| 8 | 10 | 3 | 0.0950 | 3 | 0.0056 |
| 12 | 14 | 3 | 0.0447 | 3 | 0.0130 |
| 16 | 18 | 3 | 0.0622 | 3 | 0.0050 |
| 24 | 26 | 3 | 0.1165 | 3 | 0.0053 |

![Separation Logic Entailment Steps](charts/seplogic_entailment_steps.svg)

![Frame Inference Latency](charts/seplogic_frame_inference_ms.svg)
