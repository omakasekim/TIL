# Classic McEliece & Niederreiter PQC: Binary Goppa Codes & Patterson Decoding

> **Level:** PhD Year 4

## 1. Technical Overview

Code-based cryptography (Classic McEliece / Niederreiter KEM) bases post-quantum security on the NP-hardness of generic binary syndrome decoding, offering decades of cryptanalytic confidence and ultra-compact ciphertexts at the cost of large public keys:

- **Binary Goppa Code Construction:** Over $\mathbb{F}_{2^6} = \text{GF}(2)[x]/(x^6 + x + 1)$ ($n = 64$), key generation samples a random irreducible Goppa polynomial $g(x)$ of degree $t$ (verified via Rabin's irreducibility test), builds the $mt \times n$ binary parity-check matrix $H$ with entries $\alpha_i^j / g(\alpha_i)$, and reduces it via GF(2) Gaussian elimination into systematic form $[I_{mt} \mid T]$.
- **Niederreiter Syndrome Encryption:** Encrypting a weight-$t$ error vector $e \in \{0,1\}^n$ is a single binary matrix-vector product $s = H_{\text{sys}} e^T$, yielding a tiny $mt$-bit syndrome ciphertext.
- **Patterson Algebraic Decoding:** Decryption maps the systematic syndrome to the polynomial syndrome $S(x) = \sum e_i (x - \alpha_i)^{-1} \bmod g(x)$, computes $\sqrt{S(x)^{-1} + x} \bmod g(x)$ via Frobenius squaring, solves the key equation via the Extended Euclidean Algorithm stopped at $\deg(a) \le \lfloor t/2 \rfloor$ to form $\sigma(x) = a(x)^2 + x b(x)^2$, and locates all $t$ error coordinates via Chien search.

```mermaid
flowchart LR
    A["Irreducible Goppa g(x) + Support L"] --> B["Parity-Check H -> Systematic [I | T]"]
    B --> C["Encrypt: s = H_sys * e^T (mt bits)"]
    C --> D["Syndrome Poly S(x) mod g(x)"]
    D --> E["Patterson: sqrt(S^-1 + x) + EEA -> sigma(x)"]
    E --> F["Chien Search -> Exact Weight-t Error e"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/pqc-code-based-mceliece-goppa-syndrome/poc.py
python3 -W error -m unittest discover -s Reports/pqc-code-based-mceliece-goppa-syndrome -v
```

---

## 3. Benchmark Results & Visual Analysis

Measured over $\mathbb{F}_{2^6}$ ($n = 64$, 10 randomized weight-$t$ error vectors per parameter set):

| Capacity `t` | Dimension `k` | Public Key (bits) | Syndrome CT (bits) | Key / CT Ratio | KeyGen (ms) | Encrypt (ms) | Patterson Decode (ms) | Accuracy |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `t = 2` | 52 | 624 | **12** | `52.0x` | 0.18 | 0.0011 | 0.053 | **100%** |
| `t = 3` | 46 | 828 | **18** | `46.0x` | 0.23 | 0.0012 | 0.093 | **100%** |
| `t = 4` | 40 | 960 | **24** | `40.0x` | 0.33 | 0.0012 | 0.148 | **100%** |
| `t = 5` | 34 | 1,020 | **30** | `34.0x` | 0.41 | 0.0015 | 0.228 | **100%** |
| `t = 6` | 28 | 1,008 | **36** | `28.0x` | 1.01 | 0.0018 | 0.333 | **100%** |

Across all 50 decoding trials, Patterson's algorithm achieved **100%** exact recovery of the weight-$t$ error vector while demonstrating McEliece's signature asymmetry: **28x–52x** larger public keys than ciphertexts and microsecond-level syndrome encryption.

![McEliece Key vs Ciphertext](charts/mceliece_key_vs_ciphertext.svg)

![McEliece Patterson Latency](charts/mceliece_patterson_latency.svg)
