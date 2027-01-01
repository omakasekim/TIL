# Relational Verification & Hyperproperties via Self-Composition

> **Level:** PhD Year 3

## 1. Technical Overview

Security properties such as **Non-Interference** and **Cryptographic Constant-Time Execution** are *2-safety hyperproperties*: they relate **two** execution traces of the same program $P$ on low-equivalent inputs $(l, h_1)$ and $(l, h_2)$ rather than a single trace:

- **Self-Composition ($P_1 ; P_2$):** Reduces 2-safety to standard single-trace safety by composing $P$ sequentially with a renamed copy of itself, requiring $O(L^2)$ product control locations across $L$ loop locations.
- **Lockstep Product Program ($P_1 \parallel P_2$):** Synchronizes aligned loop iterations of both copies into a single lockstep transition system, collapsing the relational proof space from $O(L^2)$ down to linear $O(L)$ control locations.
- **Side-Channel Verification:** Verifies both public-output equivalence (non-interference) and PC/memory/cycle trace equivalence (constant-time), exposing secret-dependent branching in naive square-and-multiply modular exponentiation while proving the branchless square-and-multiply-always implementation constant-time.

```mermaid
flowchart LR
    IN["Low-Equivalent Inputs (l, h1) & (l, h2)"] --> P1["Copy 1: P(l, h1) -> (out1, PC1, Mem1)"]
    IN --> P2["Copy 2: P(l, h2) -> (out2, PC2, Mem2)"]
    P1 --> REL["Relational Assertion: PC1==PC2 & Mem1==Mem2 & out1==out2"]
    P2 --> REL
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/verification-relational-hyperproperties-self-comp/poc.py
python3 -W error -m unittest discover -s Reports/verification-relational-hyperproperties-self-comp -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 2-Safety Hyperproperty Case Studies (360 Secret Pairs Checked per Program)

| Program | Non-Interference | Constant-Time (PC + Mem + Cycles) | Counterexample Witness Pair `(h1, h2)` |
| :--- | :--- | :--- | :--- |
| `vuln_modexp` | `False` | **`False`** (Leaks secret bits via branch) | `(0, 1)` |
| `ct_modexp` | `False` (Result depends on exponent) | **`True`** (Identical PC/Mem/Cycle trace) | `(0, 1)` (output only) |
| `implicit_leak` | **`False`** | **`False`** | `(0, 1)` |
| `sanitized_ni` | **`True`** | **`True`** | `None` |

### 3.2 Relational Product Space: Naive Self-Composition vs. Lockstep Product

Computed from the program shape, not explored: a $w$-bit loop has $L = 2w + 1$ control locations.

| Exponent Width | Naive Self-Composition $O(L^2)$ | Lockstep Product $O(L)$ | Reduction Factor |
| :--- | ---: | ---: | ---: |
| `4-bit` | 81 | **9** | `9x` |
| `8-bit` | 289 | **17** | `17x` |
| `16-bit` | 1,089 | **33** | `33x` |
| `32-bit` | 4,225 | **65** | **`65x`** |

![Self-Comp vs Lockstep](charts/selfcomp_vs_lockstep.svg)

![Hyperproperty Outcomes](charts/hyperproperty_outcomes.svg)
