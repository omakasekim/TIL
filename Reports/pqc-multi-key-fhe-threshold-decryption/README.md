# Multi-Key FHE (MK-RLWE) & Threshold Decryption with Smudging Noise

> **Level:** PhD Year 5

## 1. Technical Overview

Standard single-key FHE requires all participants to trust a single secret key holder. **Multi-Key / Threshold FHE** allows $N$ mutually distrusting parties to compute jointly over encrypted data without ever reconstructing the joint secret key. This module implements the $N$-of-$N$ threshold form: everyone encrypts under one joint public key, and all parties must take part in decryption.

- **CRS Public Key Aggregation:** Using a shared Common Reference String polynomial $a(X) \in R_q$, each party independently generates $(s_i, b_i = -a \cdot s_i + e_i)$. The joint public key $b_{\text{joint}} = \sum_{i=1}^N b_i$ corresponds to the implicit joint secret $s_{\text{joint}} = \sum_{i=1}^N s_i$.
- **Distributed Partial Decryption:** After homomorphic evaluation yields $(c_0, c_1)$, each party computes a partial decryption share $p_i = c_1 \cdot s_i + e_{\text{smudge},i} \pmod q$. Combining $c_0 + \sum p_i$ cancels $a \cdot s_{\text{joint}} \cdot u$ and recovers $\Delta \cdot m$.
- **Noise Flooding (Smudging):** Releasing raw $c_1 \cdot s_i$ leaks $s_i$ directly via linear algebra. Adding flooding noise $e_{\text{smudge},i}$ with bound $B_{\text{smudge}} \gg B_{\text{eval}}$ statistically hides $s_i$ with security $\approx \log_2(B_{\text{smudge}} / B_{\text{eval}})$ bits, while requiring total noise to remain below $\Delta / 2 = 524{,}288$ for exact decryption.

```mermaid
flowchart LR
    P1["Party 1..N: (s_i, b_i = -a*s_i + e_i)"] --> AGG["Joint Public Key b_joint = sum b_i"]
    AGG --> EVAL["Homomorphic Sum of N Ciphertexts"]
    EVAL --> PD["Partial Decrypt: p_i = c1*s_i + e_smudge,i"]
    PD --> COMB["Combine c0 + sum p_i -> Round / Delta -> Plaintext m"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/pqc-multi-key-fhe-threshold-decryption/poc.py
python3 -W error -m unittest discover -s Reports/pqc-multi-key-fhe-threshold-decryption -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Threshold Decryption Noise Budget Scaling by Party Count ($B_{\text{smudge}} = 2^{12}, \Delta/2 = 524{,}288$)

| Parties ($N$) | Max Combined Noise | Noise Budget Used (%) | End-to-End Time (ms) |
| :--- | ---: | ---: | ---: |
| `N = 2` | 7,339 | `1.40%` | `0.123` |
| `N = 4` | 7,132 | `1.36%` | `0.226` |
| `N = 8` | 9,604 | `1.83%` | `0.453` |
| `N = 16` | 24,528 | `4.68%` | `0.883` |

### 3.2 Smudging Noise Security vs. Decryption Reliability ($N=8$, $B_{\text{eval}} = 53$)

| Smudging Bound ($B_{\text{smudge}}$) | Flooding Security (Bits) | Avg Combined Noise | Decryption Success (%) |
| :--- | ---: | ---: | ---: |
| `2^8` | `2.27` | `820.8` | 100.0% |
| `2^10` | `4.27` | `3,435.9` | 100.0% |
| `2^12` | `6.27` | `12,235.0` | 100.0% |
| `2^14` | `8.27` | `49,118.6` | 100.0% |
| `2^16` | `10.27` | `226,204.8` | 100.0% |
| `2^17` | `11.27` | `403,010.5` | 85.0% |
| `2^18` | `12.27` | `850,085.1` | 0.0% |

Each row is 20 trials; the noise is the largest coefficient's distance from the correct value, and decryption fails once it reaches $\Delta/2 = 524{,}288$. With this 24-bit modulus at most about 10 bits of flooding security fit, far below the 40 bits or more that real deployments use.

![MK-FHE Party Noise Budget](charts/mkfhe_party_noise_budget.svg)

![MK-FHE Smudging Tradeoff](charts/mkfhe_smudging_tradeoff.svg)
