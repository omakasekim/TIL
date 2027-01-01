# CKKS Homomorphic Encryption: Approximate Arithmetic & Rescaling

> **Level:** PhD Year 3

## 1. Technical Overview

The CKKS (Cheon-Kim-Kim-Song) leveled fully homomorphic encryption scheme enables approximate SIMD arithmetic directly on encrypted real/complex vectors by treating encryption noise as least-significant rounding error:

- **Canonical Embedding:** Maps $N/2$ slots (real values here) into the cyclotomic ring $R = \mathbb{Z}[X]/(X^N + 1)$ by inverse-evaluating at the odd $2N$-th primitive roots of unity $\zeta_k = e^{i\pi(2k+1)/N}$ and scaling by $\Delta$.
- **Multiplication & Relinearization:** Multiplying two RLWE ciphertexts produces a degree-2 ciphertext $(d_0, d_1, d_2)$ whose scale squares to $\Delta^2$. Relinearization switches $d_2 s^2$ back to $(c_0, c_1)$ using a special-modulus ($P \cdot Q_L$) key-switching key.
- **CKKS Rescaling ($\text{RS}_{l \to l-1}$):** Divides ciphertext coefficients by $\Delta$ and drops one level in the modulus chain $Q_L > Q_{L-1} > \dots > Q_0$. Without rescaling, the scale explodes as $\Delta^{2^d}$ and overflows $Q_L$, destroying decryption.

```mermaid
flowchart LR
    V["Real Vector (N/2 slots)"] --> E["Canonical Embedding x Delta"]
    E --> ENC["RLWE Encrypt mod Q_L"]
    ENC --> MUL["Homomorphic Mul + Relinearize (scale Delta^2)"]
    MUL --> RS["CKKS Rescale / Delta (mod Q_{L-1}, scale Delta)"]
    RS --> DEC["Decrypt + Inverse Embedding"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/pqc-fhe-ckks-approximate-rescaling/poc.py
python3 -W error -m unittest discover -s Reports/pqc-fhe-ckks-approximate-rescaling -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Multiplicative Depth Scaling ($N = 16$, 8 SIMD Slots, $\Delta = 2^{20}$)

| Depth ($d$) | Homomorphic Op | Rescaled Max Error | Unrescaled Max Error | Rescaled $\log_2(\text{Scale})$ | Unrescaled $\log_2(\text{Scale})$ | Remaining Level |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| `Depth 1` | $x^2$ | `6.592e-05` | `6.363e-05` | **20.0** | `40.0` | `3` |
| `Depth 2` | $x^4$ | `9.064e-05` | `9.247e-05` | **20.0** | `80.0` | `2` |
| `Depth 3` | $x^8$ | **`2.639e-04`** | `2.1436` (Overflow!) | **20.0** | `160.0` | `1` |

The errors are for one seed and come mostly from the encryption noise; rescaling adds about 5 units of $1/\Delta$ ($5 \cdot 10^{-6}$) on average.

- **Polynomial Evaluation $P(x) = x^2 + x$:** Maximum slot error across all 8 SIMD slots is **`8.877e-05`** after level-matched addition.

![CKKS Scale Growth](charts/ckks_scale_growth.svg)

![CKKS Approximation Error](charts/ckks_approximation_error.svg)
