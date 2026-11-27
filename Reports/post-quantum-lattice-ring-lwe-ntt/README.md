# Post-Quantum Lattice Cryptography: Ring-LWE Encryption & Negacyclic NTT

> **Level:** PhD Year 1

## 1. Technical Overview

Lattice-based cryptosystems (such as ML-KEM / Kyber and NewHope) derive their post-quantum security from the **Ring Learning With Errors (Ring-LWE)** problem over the cyclotomic polynomial ring $R_q = \mathbb{Z}_q[x] / (x^n + 1)$:

- **Negacyclic Number Theoretic Transform (NTT):** Choosing $q = 12289 = 3 \cdot 2^{12} + 1$ guarantees a primitive $2n$-th root of unity $\psi \in \mathbb{Z}_q^*$ with $\psi^n \equiv -1 \pmod q$. Twisting coefficients by $\psi^i$, applying a radix-2 Cooley-Tukey NTT with $\omega = \psi^2$, multiplying pointwise, and untwisting by $\psi^{-i}$ reduces negacyclic polynomial multiplication from $O(n^2)$ to $O(n \log n)$ with exact coefficient-wise agreement.
- **Ring-LWE Public-Key Encryption:** Key generation publishes $(a, b = a \cdot s + e \bmod q)$ with centered-binomial secret/noise $(s, e)$. Encryption encodes bit $m \in \{0, 1\}$ into $v = b \cdot r + e_2 + \lfloor q/2 \rfloor m$, and decryption recovers $m$ from $v - u \cdot s = e \cdot r - e_1 \cdot s + e_2 + \lfloor q/2 \rfloor m$ whenever the accumulated error stays below $q/4$.

```mermaid
flowchart LR
    Poly["Polynomials a(x), b(x) in Z_q[x]/(x^n+1)"] --> Twist["Twist by psi^i (2n-th root)"]
    Twist --> NTT["Radix-2 Cooley-Tukey NTT O(n log n)"]
    NTT --> PW["Pointwise Mul in NTT Domain"]
    PW --> INTT["Inverse NTT + Untwist by psi^-i"]
    INTT --> RLWE["Ring-LWE KeyGen / Enc / Dec"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/post-quantum-lattice-ring-lwe-ntt/poc.py
python3 -W error -m unittest discover -s Reports/post-quantum-lattice-ring-lwe-ntt -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Negacyclic Multiplication Cost: Schoolbook vs. NTT (`q = 12289`)

| Ring Dimension `n` | Schoolbook Multiplications `O(n^2)` | Negacyclic NTT Multiplications `O(n log n)` | Operation Speedup |
| :--- | ---: | ---: | ---: |
| `n = 32` | 1,024 | **704** | `1.45x` |
| `n = 64` | 4,096 | **1,600** | `2.56x` |
| `n = 128` | 16,384 | **3,584** | `4.57x` |
| `n = 256` | 65,536 | **7,936** | **`8.26x`** |

### 3.2 Ring-LWE Decryption Success Rate vs. Centered-Binomial Noise Width (`n = 128, q = 12289`)

| Noise Width `eta` | Exact 128-Bit Message Recovery (%) |
| :--- | ---: |
| `eta = 4` | **100.0%** |
| `eta = 32` | **100.0%** |
| `eta = 96` | **100.0%** |
| `eta = 160` | 12.0% |
| `eta = 240` | 0.0% |

![NTT vs Schoolbook Multiplication Ops](charts/ntt_vs_schoolbook_ops.svg)

![Ring-LWE Decryption Success](charts/rlwe_decryption_success.svg)
