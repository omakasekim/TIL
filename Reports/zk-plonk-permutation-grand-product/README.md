# PLONK Arithmetization & Permutation Grand-Product Argument

> **Level:** PhD Year 2

## 1. Technical Overview

**PLONK** separates arithmetic gate semantics from circuit wiring using a universal gate equation and a copy-constraint permutation argument over a 2-adic multiplicative subgroup $H = \{1, \omega, \dots, \omega^{n-1}\} \subset \mathbb{F}_p^*$ ($p = 7 \cdot 2^{20} + 1 = 7340033$):

- **Universal Gate Identity:** Every row $i \in \{0, \dots, n-1\}$ satisfies $q_L a_i + q_R b_i + q_O c_i + q_M a_i b_i + q_C = 0$, encoding addition, multiplication, and constant gates via selector columns.
- **Disjoint Coset Wiring Tags:** Wire columns $(a, b, c)$ are uniquely tagged by disjoint cosets $H, k_1 H, k_2 H$ ($k_1 = 4, k_2 = 7$). Copy constraints partition wire positions into equivalence cycles encoded by a permutation $\sigma$.
- **Grand-Product Accumulator $Z(X)$:** Under Fiat-Shamir challenges $(\beta, \gamma)$, the prover constructs $Z(\omega^0) = 1$ with step transition $Z(\omega^{i+1}) = Z(\omega^i) \cdot \prod_{w \in \{a,b,c\}} \frac{w_i + \beta \cdot \text{id}_w(i) + \gamma}{w_i + \beta \cdot \sigma_w(i) + \gamma}$. Wire copy constraints hold if and only if $Z(\omega^n) = 1$, catching tampered wire wiring even when all local gate equations remain satisfied.
- **Scope:** The verifier here reads the witness and checks every row, so its time grows with $n$. The polynomial commitments and the quotient by $X^n - 1$ that make PLONK succinct are not modelled.

```mermaid
flowchart TD
    Circ["PLONK Circuit: Selectors (qL,qR,qO,qM,qC) + Copy Cycles"] --> Gate["Local Gate Check on Domain H"]
    Circ --> Cosets["Tag Wires with Cosets H, k1*H, k2*H & Permutation sigma"]
    Cosets --> FS["Fiat-Shamir Challenges (beta, gamma)"]
    FS --> Accum["Compute Grand-Product Z(omega^0)=1 ... Z(omega^n)"]
    Gate --> Ver{"All Gates == 0 AND Z(omega^n) == 1?"}
    Accum --> Ver
    Ver -->|"Yes"| Accept["Accept Circuit Witness"]
    Ver -->|"No"| Reject["Reject (Gate or Copy-Constraint Violation)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/zk-plonk-permutation-grand-product/poc.py
python3 -W error -m unittest discover -s Reports/zk-plonk-permutation-grand-product -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Fibonacci PLONK Circuit Scaling over $\mathbb{F}_{7340033}$

| Domain Size ($n$) | Copy Cycles | Perm Field Ops | Prover Time (ms) | Verifier Time (ms) | $Z(\omega^n)$ |
| :--- | ---: | ---: | ---: | ---: | ---: |
| 8 | 8 | 104 | 0.045 | 0.020 | 1 |
| 16 | 16 | 208 | 0.050 | 0.027 | 1 |
| 32 | 32 | 416 | 0.084 | 0.047 | 1 |
| 64 | 64 | 832 | 0.157 | 0.093 | 1 |
| 128 | 128 | 1664 | 0.295 | 0.171 | 1 |
| 256 | 256 | 3328 | 0.610 | 0.338 | 1 |

![PLONK Permutation Scaling](charts/plonk_permutation_scaling.svg)

![PLONK Copy-Constraint Cycles](charts/plonk_constraint_breakdown.svg)
