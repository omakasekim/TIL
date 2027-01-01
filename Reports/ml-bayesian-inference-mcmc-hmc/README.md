# Bayesian Inference: Metropolis-Hastings MCMC vs. Hamiltonian Monte Carlo (HMC)

> **Level:** Master's Year 1

## 1. Technical Overview

Sampling from strongly correlated high-dimensional posterior distributions (`N(0, Σ)` with `ρ = 0.92`) exposes the fundamental scaling gap between diffusive and gradient-informed Markov Chain Monte Carlo (MCMC):

- **Random-Walk Metropolis-Hastings (RWMH):** Proposes isotropic Gaussian perturbations around the current state. Along narrow correlated ridges, large steps are rejected and small steps diffuse slowly, producing high lag autocorrelation and low Effective Sample Size (ESS).
- **Hamiltonian Monte Carlo (HMC):** Introduces auxiliary momentum `p ~ N(0, I)` and simulates energy-conserving Hamiltonian trajectories `H(q, p) = U(q) + K(p)` via a symplectic **Leapfrog integrator** (`L = 8` steps, `ε = 0.18`), followed by an exact Metropolis acceptance check. Momentum carries proposals cleanly along the posterior ridge, multiplying ESS per draw by **>30x**. Each HMC draw here costs 9 gradient evaluations where RWMH needs one density evaluation, so the gain per evaluation is about 3.4x.

```mermaid
flowchart LR
    Init["State q(t) + Momentum p ~ N(0, I)"] --> LF["Symplectic Leapfrog Integration (L=8 steps)"]
    LF --> MH{"Metropolis Accept min(1, exp(-ΔH))"}
    MH -->|"Accept (~97.5%)"| Next["Low-Autocorrelation Posterior Draw q(t+1)"]
    MH -->|"Reject"| Stay["Retain q(t)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/ml-bayesian-inference-mcmc-hmc/poc.py
python3 -W error -m unittest discover -s Reports/ml-bayesian-inference-mcmc-hmc -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Posterior Sampling Efficiency (1,200 Draws, True `mean = 0`, `var = 1`, `ρ = 0.92`)

| Sampler | Accept Rate | Est. Mean (`q1`) | Est. Var (`q1`) | Est. Corr (`ρ`) | Effective Sample Size (ESS) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Random-Walk MH | 60.86% | -0.196 | 0.780 | 0.902 | 13.2 |
| **Hamiltonian MC (HMC)** | **97.50%** | **-0.027** | **1.005** | **0.915** | **406.1** |

![MCMC ESS Comparison](charts/mcmc_ess_comparison.svg)

### 3.2 Sample Autocorrelation Decay (Lags 1 to 8)

![MCMC Autocorrelation](charts/mcmc_autocorrelation.svg)
