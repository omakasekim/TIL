# Verifiable Delay Functions (VDFs): Wesolowski & Pietrzak Proofs

> **Level:** PhD Year 3

## 1. Technical Overview

A Verifiable Delay Function (VDF) computes an inherently sequential function $y = x^{2^T} \bmod N$ in an RSA group of unknown order $\phi(N)$ taking $T$ non-parallelizable squarings, while allowing any verifier to check correctness exponentially faster in $O(\log T)$ time:

- **Wesolowski's Proof ($O(1)$ Proof Size):** Derives a Fiat-Shamir prime $l = H_{\text{prime}}(x, y, T)$ and outputs a **single** group element $\pi = x^{\lfloor 2^T / l \rfloor} \bmod N$ computed via streaming long division. The verifier computes $r = 2^T \bmod l$ in $O(\log T)$ time and checks $\pi^l \cdot x^r \equiv y \pmod N$.
- **Pietrzak's Proof ($O(\log T)$ Proof Size):** Recursively halves the delay $T \to T/2$ by publishing midpoints $\mu_i = x_i^{2^{T/2^i}} \bmod N$ and folding $(x_i, y_i) \to (x_i^{r_i} \mu_i, \mu_i^{r_i} y_i)$, requiring $\log_2(T)$ group elements.
- **Soundness:** Elements are taken in $\mathbb{Z}_N^* / \{\pm 1\}$ and written as $\min(v, N - v)$; both verifiers refuse any other form. This step matters: $-1$ has known order 2, so without it a prover can build passing Wesolowski and Pietrzak proofs for the false output $N - y$. The test suite carries out both attacks and checks that they fail.
- **Demo modulus:** $N = (2^{127} - 1)(2^{127} + 1059)$ has 255 bits and public factors, so the delay here can be shortcut. A real VDF needs a 2048-bit $N$ whose factors nobody knows.

```mermaid
flowchart LR
    X["Input x, Delay T"] --> EV["Sequential Squaring: y = x^(2^T) mod N (O(T))"]
    EV --> W["Wesolowski: pi = x^(floor(2^T/l)) (1 elem)"]
    EV --> P["Pietrzak: Recursive Halving mu_1..mu_{log T}"]
    W --> VW["Verify pi^l * x^(2^T mod l) == y (O(log T))"]
    P --> VP["Verify log2(T) Fold Steps (O(log T))"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/distributed-verifiable-delay-functions-vdf/poc.py
python3 -W error -m unittest discover -s Reports/distributed-verifiable-delay-functions-vdf -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Sequential Evaluation $O(T)$ vs. Verification $O(\log T)$ (255-bit RSA Group)

| Delay Parameter ($T$) | Prover Eval (ms) | Wesolowski Verify (ms) | Pietrzak Verify (ms) | Wesolowski Proof Elems | Pietrzak Proof Elems | Wesolowski Speedup |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `T = 1,024` | `0.267` | **`0.100`** | `0.466` | **1** | 10 | `2.7x` |
| `T = 4,096` | `1.058` | **`0.141`** | `0.559` | **1** | 12 | `7.5x` |
| `T = 16,384` | `8.736` | `0.993` | `0.680` | **1** | 14 | `8.8x` |
| `T = 65,536` | `21.823` | **`0.156`** | `0.869` | **1** | 16 | **`140.2x`** |

![VDF Eval vs Verify](charts/vdf_eval_vs_verify.svg)

![VDF Proof Sizes](charts/vdf_proof_sizes.svg)
