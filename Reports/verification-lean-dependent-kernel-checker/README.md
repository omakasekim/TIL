# Minimal Dependent Type Theory Kernel Checker (Calculus of Constructions)

> **Level:** PhD Year 4

## 1. Technical Overview

Proof assistants like Lean 4 and Rocq follow the **de Bruijn criterion**: complex tactics and elaborators are untrusted, while all soundness rests on a tiny, auditable **trusted kernel** that independently typechecks the resulting proof terms:

- **Core Calculus of Constructions + Inductives:** Implements a universe hierarchy (`Sort 0 = Prop`, `Sort 1 = Type 0`, ... with impredicative `Prop` rule), dependent products `Pi (x : A), B x`, capture-avoiding substitution, `Nat` with its dependent eliminator `Nat.rec`, and propositional equality (`Eq`, `Refl`, `Eq.rec`).
- **WHNF & Definitional Equality (`is_def_eq`):** Evaluates terms to Weak-Head Normal Form via $\beta$-reduction (lambda application), $\delta$-reduction (unfolding definitions), and $\iota$-reduction (eliminators on `Zero`, `Succ`, `Refl`), checking structural $\alpha$-equivalence under fresh binders.
- **Proof-by-Computation & Soundness:** Verifies polymorphic identity, Modus Ponens, Leibniz equality symmetry (`eq_symm`) and transitivity (`eq_trans`), and computational arithmetic proofs (`add 15 16 = 31` via `Refl`) while rejecting false equalities (`2 = 3`) and ill-typed applications.

```mermaid
flowchart LR
    A["Untrusted Proof Term AST"] --> B["Bidirectional Kernel (infer / infer_sort)"]
    B --> C["WHNF Reducer (beta + delta + iota)"]
    C --> D["Definitional Equality (alpha + conversion)"]
    D --> E{"Type Matches Claim?"}
    E -- "Yes" --> F["Accepted into Kernel Environment"]
    E -- "No" --> G["TypeErrorKernel Raised"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/verification-lean-dependent-kernel-checker/poc.py
python3 -W error -m unittest discover -s Reports/verification-lean-dependent-kernel-checker -v
```

---

## 3. Benchmark Results & Visual Analysis

Measured across 8 dependent-type theorems & definitions in the minimal trusted kernel (unsound proof `2 = 3` rejected):

| Theorem / Definition | AST Nodes | WHNF Reduction Steps | Kernel Check Time (ms) | Verified |
| :--- | ---: | ---: | ---: | :---: |
| `poly_id` | 10 | 0 | **0.017** | Yes |
| `modus_ponens` | 24 | 0 | **0.026** | Yes |
| `eq_symm` | 40 | 2 | **0.046** | Yes |
| `eq_trans` | 52 | 2 | **0.061** | Yes |
| `nat_add` | 21 | 4 | **0.026** | Yes |
| `add_3_4_rfl` | 32 | 13 | **0.046** | Yes |
| `add_8_9_rfl` | 62 | 28 | **0.084** | Yes |
| `add_15_16_rfl` | 104 | 49 | **0.160** | Yes |

Propositional proofs (`eq_symm`, `eq_trans`) require only 2 WHNF reductions, whereas computational proofs-by-reflection (`add_15_16_rfl`) scale linearly with the inductive recursion depth (49 $\beta/\delta/\iota$ steps in **0.160 ms**).

![Kernel Check Latency](charts/kernel_check_latency.svg)

![Kernel Reductions vs AST](charts/kernel_reductions_vs_ast.svg)
