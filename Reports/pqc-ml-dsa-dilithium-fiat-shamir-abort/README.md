# ML-DSA (CRYSTALS-Dilithium): Fiat-Shamir with Aborts

> **Level:** PhD Year 3

## 1. Technical Overview

ML-DSA (NIST FIPS 204 / CRYSTALS-Dilithium) builds lattice-based digital signatures over the Module-LWE ring $R_q = \mathbb{Z}_q[X]/(X^n + 1)$ ($q = 8380417$) using Lyubashevsky's **Fiat-Shamir with Aborts** paradigm:

- **Masking & Challenge:** The signer samples a uniform masking vector $y \in [-\gamma_1 + 1, \gamma_1]^{l \times n}$, computes $w = A y$ and $w_1 = \text{HighBits}(w, 2\gamma_2)$, derives a sparse challenge $c \in \{-1, 0, 1\}^n$ of Hamming weight $\tau$, and forms $z = y + c s_1$.
- **Rejection Sampling (Aborts):** Without rejection sampling, $z = y + c s_1$ shifts the support by $c s_1$ and leaks secret $s_1$ over repeated signatures via $\mathbb{E}[c^\top z] = \tau s_1$. By aborting whenever $\|z\|_\infty \ge \gamma_1 - \beta$ ($\beta = \tau \eta$) or $\|\text{LowBits}(w - c s_2)\|_\infty \ge \gamma_2 - \beta$, accepted signatures are distributed uniformly on $[-(\gamma_1 - \beta) + 1, \gamma_1 - \beta - 1]$, completely independent of $s_1$.
- **Acceptance Probability:** The expected repetition count scales as $(1 - \beta/\gamma_1)^{-l n} \approx e^{l n \beta / \gamma_1}$, trading off signature compactness ($\gamma_1$) against signing throughput.

```mermaid
flowchart LR
    Y["Sample Mask y in [-gamma1+1, gamma1]"] --> W["w = A*y; w1 = HighBits(w)"]
    W --> C["Challenge c = H(msg || w1) (weight tau)"]
    C --> Z["z = y + c*s1"]
    Z --> CHK{"||z||_inf < gamma1 - beta AND LowBits < gamma2 - beta?"}
    CHK -- "No (Abort)" --> Y
    CHK -- "Yes (Accept)" --> SIG["Output Signature (z, c)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/pqc-ml-dsa-dilithium-fiat-shamir-abort/poc.py
python3 -W error -m unittest discover -s Reports/pqc-ml-dsa-dilithium-fiat-shamir-abort -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Signing Repetition Rate vs. Masking Ratio $\gamma_1 / \beta$ ($q = 8380417, n = 32, l = 2, \beta = 12$)

| Ratio $\gamma_1 / \beta$ | $\gamma_1$ | Empirical Avg Attempts | Theoretical $1/p_{\text{acc}}$ | Empirical Abort Rate |
| :--- | ---: | ---: | ---: | ---: |
| `32` | 384 | `7.95` | `7.63` | `87.4%` |
| `64` | 768 | `2.60` | `2.74` | `61.5%` |
| `128` | 1,536 | `1.55` | `1.65` | `35.5%` |
| `256` | 3,072 | `1.25` | `1.28` | `20.0%` |

### 3.2 Statistical Secret-Key Leakage Over 300 Signatures ($\eta = 4, \tau = 6, \gamma_1 = 240$)

- **With Rejection Sampling (Aborts Enabled):** Cosine alignment between $\sum c^\top z$ and secret $s_1$ = **`0.1643`** (noise floor).
- **Without Aborts (Naive Signing):** Cosine alignment = **`0.6432`** (**3.91x** stronger leakage, recovering the direction of $s_1$).

![ML-DSA Abort Attempts](charts/mldsa_abort_attempts.svg)

![ML-DSA Secret Leakage](charts/mldsa_secret_leakage.svg)
