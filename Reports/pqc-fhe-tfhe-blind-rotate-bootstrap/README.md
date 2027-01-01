# TFHE Functional Bootstrapping & Blind Rotation

> **Level:** PhD Year 3

## 1. Technical Overview

TFHE (Fast Fully Homomorphic Encryption over the Torus) achieves **unbounded homomorphic circuit depth** by refreshing noisy LWE ciphertexts after every gate via **Programmable/Functional Bootstrapping**:

- **LWE Phase-to-Exponent Mapping:** An LWE ciphertext $(a, b) \in \mathbb{Z}_q^n \times \mathbb{Z}_q$ with $q = 2N$ maps its decryption phase $\varphi = b - \langle a, s \rangle \bmod 2N$ directly onto the negacyclic monomial $X^{-\varphi} \bmod (X^N + 1)$.
- **Blind Rotation via CMux & RGSW External Product:** Starting from a trivial RLWE accumulator holding a rotated Look-Up Table test polynomial $X^{-b} \cdot T(X)$, the evaluator iterates over each secret key bit encrypted as an RGSW bootstrapping key $\text{BK}_i = \text{RGSW}(s_i)$ and applies $\text{ACC} \leftarrow \text{CMux}(\text{BK}_i, \text{ACC}, X^{a_i}\text{ACC})$ using gadget-decomposed external products $\text{RLWE} \boxdot \text{RGSW}$.
- **Sample Extraction, Key Switch & Noise Reset:** Extracting the constant term of $X^{-\varphi} \cdot T(X)$ yields an LWE ciphertext under the ring key modulo $2^{16}$. A key switch and a modulus switch bring it back to the first key modulo 64. Its noise does not depend on the input noise. The whole step uses public evaluation keys only; the parameters are toy sizes and give no security.

```mermaid
flowchart LR
    LWE["Noisy LWE (a, b) mod 2N"] --> INIT["Init ACC = (0, X^{-b} * T(X))"]
    INIT --> BR["Blind Rotation Loop: ACC = CMux(RGSW(s_i), ACC, X^{a_i} ACC)"]
    BR --> SE["SampleExtract(coeff 0)"]
    SE --> KS["Key Switch to s_lwe + Modulus Switch to Z_64"]
    KS --> OUT["Refreshed LWE (Noise Reset -> Constant)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/pqc-fhe-tfhe-blind-rotate-bootstrap/poc.py
python3 -W error -m unittest discover -s Reports/pqc-fhe-tfhe-blind-rotate-bootstrap -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Single Bootstrapping & Key Generation ($n_{\text{LWE}} = 6, N_{\text{RLWE}} = 32, B_g = 16$)

- **Bootstrapping and Key-Switching Key Generation:** `4.514 ms`
- **Single Bootstrapping Latency:** `6.73 ms` (`16/16` = **100%** accuracy, average phase error `0.312` in $\mathbb{Z}_{64}$)

### 3.2 Sequential Homomorphic NAND Chain: Bootstrapped vs. Unbootstrapped

| Gate Depth ($d$) | With Bootstrap Acc (%) | Without Bootstrap Acc (%) | With Bootstrap Avg Phase Error | Without Bootstrap Avg Phase Error |
| :--- | ---: | ---: | ---: | ---: |
| `d = 1` | **100.0%** | `99.8%` | `0.38` | `8.78` |
| `d = 2` | **100.0%** | `51.0%` | `0.38` | `22.24` |
| `d = 3` | **100.0%** | `50.2%` | `0.12` | `20.84` |
| `d = 4` | **100.0%** | `49.8%` | `0.25` | `17.52` |
| `d = 6` | **100.0%** | `50.0%` | `0.12` | `24.00` |
| `d = 8` | **100.0%** | `50.0%` | `0.62` | `24.00` |

The phase error is the distance from the encoding ($\pm 8$) of the correct bit; 8 or more can decrypt wrongly. Averages are over 8 runs with and 400 runs without bootstrapping. Without it, two things go wrong at once: every gate doubles the noise, and $8 - c_1 - c_2$ leaves the $\pm 8$ encoding (two zeros give $+24$). From depth 2 on the result is no better than a coin toss.

![TFHE Bootstrap Accuracy](charts/tfhe_bootstrap_accuracy.svg)

![TFHE Noise Reset](charts/tfhe_noise_reset.svg)
