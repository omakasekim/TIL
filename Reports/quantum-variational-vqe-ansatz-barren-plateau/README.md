# Variational Quantum Eigensolver (VQE): Ansatz Expressibility & Barren Plateaus

> **Level:** PhD Year 3

## 1. Technical Overview

The Variational Quantum Eigensolver (VQE) prepares a parameterized trial state $|\psi(\boldsymbol{\theta})\rangle = U(\boldsymbol{\theta})|0\rangle^{\otimes n}$ using a Hardware-Efficient Ansatz (HEA) of $R_y(\theta)$ rotation layers and CNOT entangling chains, then minimizes $\langle\psi(\boldsymbol{\theta})|H|\psi(\boldsymbol{\theta})\rangle$ with a classical optimizer:

- **Exact Parameter-Shift Rule Gradients:** For Pauli-generated rotation gates $R_y(\theta_k) = e^{-i\theta_k Y/2}$, exact analytical gradients require no finite-difference approximation:
  $$\frac{\partial E}{\partial \theta_k} = \frac{1}{2}\Big(E\!\left(\theta_k + \tfrac{\pi}{2}\right) - E\!\left(\theta_k - \tfrac{\pi}{2}\right)\Big)$$
  On the 2-qubit Transverse-Field Ising Hamiltonian $H = -Z_0 Z_1 - 0.5(X_0 + X_1)$, VQE converges directly to the analytical ground state $E_0 = -\sqrt{2} \approx -1.414214$.
- **Cost-Function-Dependent Barren Plateaus (McClean et al. / Cerezo et al.):** When initializing deep or globally measured variational circuits randomly, the gradient variance $\operatorname{Var}[\partial_{\theta_0} C]$ vanishes exponentially with qubit count $n$ ($\sim 2^{-n}$) under a **global** cost $C_G = 1 - |\langle 0^n|\psi(\boldsymbol{\theta})\rangle|^2$, whereas a **local** cost $C_L = \frac{1}{2}\big(1 - \frac{1}{n}\sum_{q=1}^{n}\langle Z_q\rangle\big)$ at shallow depth ($L=2$) maintains polynomially bounded gradient variance.

```mermaid
flowchart LR
    T["Parameters theta"] --> C["HEA Circuit: [R_y(theta) -> CNOT Chain] x L"]
    C --> M["Statevector |psi(theta)> (2^n Amplitudes)"]
    M --> CG["Global Cost C_G = 1 - |<0^n|psi>|^2 (Barren Plateau ~2^-n)"]
    M --> CL["Local Cost C_L = 0.5*(1 - mean<Z_q>) (Trainable at Shallow Depth)"]
    M --> PS["Parameter-Shift Rule: 0.5*(E(theta+pi/2) - E(theta-pi/2))"]
    PS -->|"Gradient Descent"| T
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/quantum-variational-vqe-ansatz-barren-plateau/poc.py
python3 -W error -m unittest discover -s Reports/quantum-variational-vqe-ansatz-barren-plateau -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 VQE Ground-State Convergence (2-Qubit Ising $H = -Z_0 Z_1 - 0.5(X_0 + X_1)$)

- **Exact Ground-State Energy ($E_0 = -\sqrt{2}$):** `-1.414214`
- **VQE Final Energy (60 Parameter-Shift steps, `lr = 0.4`):** **`-1.414196`** (`abs_error = 1.8e-05`)
- **Sampled Trajectory (Steps 0, 10, 20, 30, 40, 50, 60):** `0.0762 -> -1.3354 -> -1.4060 -> -1.4128 -> -1.4139 -> -1.4141 -> -1.4142`

### 3.2 Barren Plateau Gradient Variance Scaling ($L=2$, 40 Random Initializations per $n$)

| Qubits ($n$) | Global Cost $\operatorname{Var}[\partial_{\theta_0} C_G]$ | Local Cost $\operatorname{Var}[\partial_{\theta_0} C_L]$ | $-\log_{10}(\operatorname{Var}_G)$ | $-\log_{10}(\operatorname{Var}_L)$ | Local / Global Variance Ratio |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `n = 2` | `0.045536` | `0.043976` | `1.34` | `1.36` | `1.0x` |
| `n = 3` | `0.017718` | `0.015294` | `1.75` | `1.82` | `0.9x` |
| `n = 4` | `0.002154` | `0.007911` | `2.67` | `2.10` | `3.7x` |
| `n = 5` | `0.003698` | `0.009655` | `2.43` | `2.02` | `2.6x` |
| `n = 6` | `0.000447` | `0.004878` | `3.35` | `2.31` | **`10.9x`** |
| `n = 7` | `0.000538` | `0.005847` | `3.27` | `2.23` | **`10.9x`** |

At $n=7$, global-cost gradient variance has already collapsed by nearly two orders of magnitude relative to $n=2$, while the local-cost variance remains **$10.9\times$** larger.

![Barren Plateau Gradient Variance Scaling](charts/vqe_barren_plateau_scaling.svg)

![VQE Ising Ground-State Convergence](charts/vqe_ising_convergence.svg)
