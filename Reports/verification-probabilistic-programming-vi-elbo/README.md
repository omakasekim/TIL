# Probabilistic Programming: Variational Inference, ELBO & Variance Reduction

> **Level:** PhD Year 5

## 1. Technical Overview

**Variational Inference (VI)** casts Bayesian posterior inference $p(z \mid x)$ as deterministic optimization over a tractable variational family $q_\phi(z)$ by maximizing the **Evidence Lower Bound (ELBO)**:

$$\text{ELBO}(\phi) = \mathbb{E}_{q_\phi(z)}[\log p(x, z) - \log q_\phi(z)] = \log p(x) - \text{KL}(q_\phi(z) \parallel p(z \mid x))$$

The core algorithmic challenge in probabilistic programming is estimating $\nabla_\phi \text{ELBO}(\phi)$ with low Monte Carlo variance:

- **Black-Box VI (Score-Function / REINFORCE):** Uses the log-derivative trick $\nabla_\phi \mathbb{E}_{q_\phi}[f(z)] = \mathbb{E}_{q_\phi}[f(z)\nabla_\phi \log q_\phi(z)]$. Applies to discrete and non-differentiable models, but exhibits high gradient variance.
- **BBVI + Control Variate (Leave-One-Out Baseline):** Subtracts from each sample's weight $w_i = \log p(x, z_i) - \log q_\phi(z_i)$ the mean weight of the *other* samples, $b_i = \frac{1}{n-1}\sum_{j \neq i} w_j$. Because $b_i$ is independent of $h_i = \nabla_\phi \log q_\phi(z_i)$, which has zero expectation, the estimate stays unbiased while its variance drops. (The mean over all $n$ samples would shrink the expected gradient by the factor $1 - 1/n$.)
- **Pathwise Gradient (Reparameterization Trick):** Expresses $z = \mu + \sigma \epsilon$ with $\epsilon \sim \mathcal{N}(0, 1)$, pushing $\nabla_\phi$ inside the expectation to leverage $\nabla_z \log p(x, z)$ directly, for the lowest gradient variance of the three away from the optimum.

```mermaid
flowchart LR
    MOD["Generative Model p(x, z)"] --> OBJ["ELBO(phi) = E_q[log p(x,z) - log q(z)]"]
    OBJ --> SF["REINFORCE Score Function (High Variance)"]
    OBJ --> CV["BBVI + Leave-One-Out Baseline (Reduced Variance)"]
    OBJ --> REP["Pathwise Reparameterization z = mu + sigma * eps (Lowest Variance)"]
    SF --> OPT["Stochastic Ascent -> q_phi(z) ~ p(z | x)"]
    CV --> OPT
    REP --> OPT
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/verification-probabilistic-programming-vi-elbo/poc.py
python3 -W error -m unittest discover -s Reports/verification-probabilistic-programming-vi-elbo -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Conjugate Normal-Normal Posterior Benchmark (Exact Posterior: $\mu = 2.3187$, $\sigma = 0.3413$)

| Gradient Estimator | Gradient Variance | Estimated $\hat{\mu}$ | Estimated $\hat{\sigma}$ | Final $\text{KL}(q \parallel p)$ | Runtime (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `BBVI (REINFORCE)` | `224.96` | `2.5412` | `0.5471` | `0.52541` | `3.33` |
| `BBVI + Control Variate` | `48.74` | `2.3187` | `0.3413` | `0.00000` | `3.59` |
| `Pathwise (Reparam)` | `9.41` | `2.3437` | `0.3781` | `0.01390` | `1.39` |

- **Variance Hierarchy:** Measured at $\mu = 1, \sigma = 1$ with 8 samples per estimate, empirical gradient variance follows $\text{Var}(\text{Pathwise}) < \text{Var}(\text{BBVI+CV}) < \text{Var}(\text{REINFORCE})$, with the control variate cutting variance by `4.6x` (`224.96` to `48.74`) and the pathwise reparameterization estimator reducing it by `23.9x` (`224.96` to `9.41`) at `2.4x` lower wall-clock cost (`1.39 ms`).
- **Near the Optimum the Order Flips:** When $q_\phi$ equals the posterior, every weight $w_i$ is the same constant, so the control-variate gradient is exactly zero while the pathwise gradient keeps its noise. The control-variate run therefore ends at $\text{KL} = 0.00000$ and the pathwise run at `0.01390`, although the pathwise run is ahead up to step 60.

![ELBO Gradient Variance](charts/elbo_gradient_variance.svg)

![Variational Inference KL Convergence](charts/vi_kl_convergence.svg)
