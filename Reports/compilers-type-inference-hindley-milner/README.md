# Hindley-Milner Type Inference (Algorithm W)

> **Level:** Master's Year 1

## 1. Technical Overview

Damas-Milner **Algorithm W** infers principal (most general) polymorphic types without explicit type annotations in ML-family languages:

- **Robinson Unification & Occurs Check:** Solves structural type equations (`TFun`, `TPair`, `TCon`, `TVar`) to produce a Most General Unifier (MGU) substitution. The occurs check rejects cyclic infinite types such as `\x. x x` (`t1 = t1 -> t2`).
- **Let-Polymorphism (`gen` / `inst`):** At `let x = e1 in e2`, free type variables of `e1`'s inferred type not present in the enclosing environment are universally quantified (`∀α. τ`). Each occurrence of `x` in `e2` instantiates `∀α. τ` with fresh type variables, allowing `id` to be used simultaneously at `Int` and `Bool`.
- **Complexity Characteristic:** While practical programs infer in nearly linear time, nested polymorphic pair-duplication `let`-chains demonstrate Algorithm W's DEXPTIME worst-case principal type-tree expansion relative to AST size.

```mermaid
flowchart TD
    AST["Untyped Lambda AST (Var, Abs, App, Let, If, Pair)"] --> W["Algorithm W Traversal"]
    W -->|"Let Binding"| Gen["Generalize: forall(ftv(t) - ftv(env)). t"]
    W -->|"Var Lookup"| Inst["Instantiate Scheme with Fresh TVars"]
    W -->|"App / If"| Unify["Robinson Unification + Occurs Check"]
    Unify -->|"MGU Subst"| Principal["Principal Type & Substitution"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/compilers-type-inference-hindley-milner/poc.py
python3 -W error -m unittest discover -s Reports/compilers-type-inference-hindley-milner -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Nested Polymorphic Let-Pair Chain Scaling

| Chain Depth | AST Nodes | Inferred Type Nodes | Unification Steps | Fresh Type Variables |
| :--- | ---: | ---: | ---: | ---: |
| Depth 1 | 6 | 5 | 0 | 2 |
| Depth 2 | 13 | 9 | 6 | 7 |
| Depth 3 | 20 | 33 | 12 | 12 |
| Depth 4 | 27 | 513 | 18 | 17 |

![HM Inference Scaling](charts/hm_inference_scaling.svg)

![HM AST vs Type Size](charts/hm_ast_vs_type_size.svg)
