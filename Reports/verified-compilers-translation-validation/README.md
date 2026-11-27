# Verified Compilers: Translation Validation via Symbolic Polynomial Equivalence

> **Level:** PhD Year 1

## 1. Technical Overview

Instead of formally proving an entire optimizing compiler correct once (full compiler verification), **Translation Validation** (Pnueli, Necula, CompCert) verifies each individual compilation run by checking semantic equivalence between the source IR and the optimized target IR:

- **Optimizing Compiler Pipeline:** Applies Constant Folding, Algebraic Strength Reduction (`x * 2 -> x + x`, `x - x -> 0`, `x * 1 -> x`), Commutative Common Subexpression Elimination (CSE), and backward-liveness Dead Code Elimination (DCE).
- **Symbolic Polynomial Validator:** Symbolically executes both source and optimized SSA IR into canonical multivariate polynomials in $\mathbb{Z}[x_0, x_1, \dots]$ (mapping sorted monomial tuples to exact integer coefficients). The compilation is accepted iff every live output register has an identical normal form, catching 100% of injected miscompilation bugs regardless of how complex the optimizer is.

```mermaid
flowchart LR
    Src["Source SSA IR"] --> Opt["Untrusted Optimizer (Fold + Strength-Red + CSE + DCE)"]
    Src --> Sym1["Symbolic Eval -> Canonical Poly in Z[x,y,z]"]
    Opt -->|"Target IR"| Sym2["Symbolic Eval -> Canonical Poly in Z[x,y,z]"]
    Sym1 --> Eq{"Exact Normal-Form Equality?"}
    Sym2 --> Eq
    Eq -->|"Match"| Acc["Accept Validated Binary"]
    Eq -->|"Mismatch"| Rej["Reject Miscompilation"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/verified-compilers-translation-validation/poc.py
python3 -W error -m unittest discover -s Reports/verified-compilers-translation-validation -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 IR Reduction & Validation Accuracy Across 4 Kernels

| Benchmark Kernel | Source IR Insts | Optimized IR Insts | Reduction | Sound Pass Accepted | Injected Bug Caught |
| :--- | ---: | ---: | ---: | :---: | :---: |
| `affine_kernel` | 7 | **2** | 71.4% | **Yes** | **Yes** |
| `poly_cse` | 5 | **3** | 40.0% | **Yes** | **Yes** |
| `const_chain` | 7 | **1** | **85.7%** | **Yes** | **Yes** |
| `bilinear_opt` | 6 | **3** | 50.0% | **Yes** | **Yes** |

![Compiler IR Reduction](charts/compiler_ir_reduction.svg)

![Translation Validation Accuracy](charts/translation_validation_accuracy.svg)
