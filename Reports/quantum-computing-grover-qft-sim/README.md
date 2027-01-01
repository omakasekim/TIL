# Quantum Computing: Pure-Python Statevector Simulator (Grover's Search & QFT)

> **Level:** PhD Year 1

## 1. Technical Overview

This module implements an exact complex statevector quantum circuit simulator over $2^n$ amplitudes using only Python's standard library (`cmath`), executing two foundational quantum algorithms:

- **Grover's Unstructured Search ($O(\sqrt{N})$):** Prepares the uniform superposition $|s\rangle = H^{\otimes n}|0\rangle$ and repeatedly applies the phase oracle $U_f$ (negating the target amplitude) followed by the diffusion operator $2|s\rangle\langle s| - I$ (inversion about the mean). Each iteration rotates the state vector toward $|\text{target}\rangle$, peaking at $\sin^2((2k+1)\arcsin N^{-1/2})$ after $k \approx \frac{\pi}{4}\sqrt{N}$ oracle queries ($94.53\%$ at $N = 8$, above $99\%$ from $N = 32$ on in the table below) (quadratic speedup over classical $N/2$).
- **Quantum Fourier Transform (QFT & Inverse QFT):** Synthesized at the gate level using Hadamard gates, controlled phase rotations $C\text{-}R_k$, and bit-reversal SWAP gates. Applied to a periodic superposition of period $r = 4$ on $n = 6$ qubits ($N = 64$), QFT concentrates 100% probability onto the exact frequency multiples $\{0, 16, 32, 48\}$ with roundtrip fidelity $|\langle \psi | \text{QFT}^\dagger \text{QFT} | \psi \rangle|^2 = 1.0$.

```mermaid
flowchart LR
    Init["|0...0> -> H^{\otimes n} -> Uniform |s>"] --> Grover["Grover Loop (pi/4 * sqrt(N) iters): Oracle U_f + Diffusion"]
    Grover --> Meas["Measure |target> with >94% Probability (N >= 8)"]
    Per["Periodic State (period r=4, N=64)"] --> QFT["Gate-Level QFT (H + C-Rk + SWAP)"]
    QFT --> Peaks["Exact Frequency Peaks {0, 16, 32, 48} (0.25 each)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/quantum-computing-grover-qft-sim/poc.py
python3 -W error -m unittest discover -s Reports/quantum-computing-grover-qft-sim -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Grover's Search vs. Classical Unstructured Search

| Qubits `n` (States `N`) | Classical Avg Queries (`N/2`) | Grover Oracle Queries | Target Measurement Probability |
| :--- | ---: | ---: | ---: |
| `n = 3 (N = 8)` | 4.0 | **2** | 94.53% |
| `n = 4 (N = 16)` | 8.0 | **3** | 96.13% |
| `n = 5 (N = 32)` | 16.0 | **4** | **99.92%** |
| `n = 6 (N = 64)` | 32.0 | **6** | **99.66%** |

### 3.2 QFT Period-Finding Verification (`n = 6`, `N = 64`, `r = 4`)

- **Roundtrip Fidelity (`QFT† · QFT`):** `1.0000000000`
- **Measured Frequency Peaks:** `{0: 0.25, 16: 0.25, 32: 0.25, 48: 0.25}` (exact $N / r = 16$ spacing)

![Grover vs Classical Queries](charts/grover_vs_classical_queries.svg)

![Grover Amplitude Amplification Curve](charts/grover_amplification_curve.svg)
