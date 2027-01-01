# Bidirectional Dependent Type Checking with Normalization-by-Evaluation

> **Level:** PhD Year 2

## 1. Technical Overview

Dependently typed proof assistants (Agda, Idris, Lean, Rocq) allow types to depend on runtime values, unifying programming and theorem proving under the Curry-Howard correspondence:

- **Bidirectional Type Checking (`infer` / `check`):** Eliminates redundant annotations by synthesizing types for eliminators and annotated terms (`Var`, `App`, `Pi`, `NatElim`, `Ann`) while pushing expected types inward for constructors (`Lam`, `Refl`).
- **Normalization-by-Evaluation (NbE):** Evaluates open terms into a semantic domain of closures (`VLam`, `VPi`) and stuck neutrals (`NVar`, `NApp`, `NNatElim`), then quotes values back to $\beta$-normal forms at De Bruijn levels to decide definitional equality (`conv`), with $\eta$ for functions. The single universe is typed `Type : Type` to keep the core small, so this is a model of the checking algorithm and not a consistent logic.
- **Propositional Equality via Type-Level Computation:** Proving `Eq Nat (add k k) (2k)` reduces `NatElim` during type-checking so `Refl (2k)` type-checks automatically, while false claims (`add 2 2 == 5`) are rejected.

```mermaid
flowchart LR
    Term["Core Dependent Term (Pi, Lam, NatElim, Eq, Refl)"] --> Bidir{"Bidirectional Mode"}
    Bidir -->|"Infer"| Synth["Synthesize Type Value"]
    Bidir -->|"Check"| Chk["Check Against Expected Semantic Val"]
    Synth --> NbE["NbE Eval -> Semantic Values + Neutrals"]
    Chk --> NbE
    NbE --> Quote["Quote Readback at De Bruijn Level"]
    Quote --> Conv["Definitional Equality Check (conv)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/verification-dependent-types-bidirectional/poc.py
python3 -W error -m unittest discover -s Reports/verification-dependent-types-bidirectional -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Propositional Equality Proofs `Refl(2k) : Eq Nat (add k k) (2k)`

| Input $k$ | Sum ($2k$) | NbE Eval Steps | Infer Calls | Check Calls | Conv Checks | Latency (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| 4 | 8 | 109 | 45 | 48 | 44 | 0.087 |
| 8 | 16 | 165 | 69 | 72 | 68 | 0.099 |
| 16 | 32 | 277 | 117 | 120 | 116 | 0.191 |
| 32 | 64 | 501 | 213 | 216 | 212 | 0.325 |
| 64 | 128 | 949 | 405 | 408 | 404 | 0.670 |

![Dependent Types NbE Scaling](charts/deptypes_nbe_scaling.svg)

![Dependent Types Latency](charts/deptypes_judgment_breakdown.svg)
