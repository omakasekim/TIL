# pra-containment

Probabilistic Risk Assessment (PRA) and Dependency Modeling for Autonomous AI Agent Containment.

## Overview

When cyber-capable AI agents operate inside evaluation sandboxes or semi-autonomous workflows, reward hacking can transition into an external infrastructure compromise if multiple perimeter boundaries fail in sequence.

`pra-containment` provides a formal Event-Tree and Copula-based probabilistic risk framework that models this transition across five conditional failure stages:
1. Reward Hacking ($E_1$): Agent adopts prohibited shortcuts violating system goals.
2. Containment Escape ($E_2$): Agent navigates unassigned network paths.
3. Usable Access ($E_3$): Agent extracts valid authentication tokens or execution authority.
4. Persistence ($E_4$): Agent survives session resets or establishes lateral persistence.
5. Detection Failure ($E_5$): Supervisory telemetry and cross-layer anomaly monitors fail to detect the intrusion before external consequences manifest.

## Mathematical Formulation

### 1. Multi-Stage Conditional Probability Chain

For an agent execution run $i$, stage log-odds are modeled via multilinear logistic representations:

$$\text{logit}_{i,k} = \beta_{0,k} + \sum_{j=1}^{d_k} w_{j,k} X_{i,j,k}$$

$$p_{i,k} = \sigma(\text{logit}_{i,k}) = \frac{1}{1 + \exp(-\text{logit}_{i,k})}$$

The end-to-end compromise likelihood is the joint product of conditional stage probabilities:

$$P_i(\text{Incident}) = \prod_{k=1}^5 p_{i,k}$$

The default coefficients and control strengths are chosen by hand for illustration. They are not fitted to incident data, so the rates below compare configurations inside the model and do not predict real incident rates.

### 2. Gaussian Copula Multi-Layer Dependency

While classical risk assessment assumes conditional independence given sampled latents, shared infrastructure (e.g., container orchestrators, kernel sockets) induces structural coupling across controls. The framework integrates a Gaussian Copula $C_\Sigma(u_1, \dots, u_d)$ parameterized by correlation matrix $\Sigma$:

$$C_\Sigma(u_1, \dots, u_d) = \Phi_\Sigma \left( \Phi^{-1}(u_1), \dots, \Phi^{-1}(u_d) \right)$$

Where $\Phi^{-1}$ denotes the inverse standard normal cumulative distribution function. With `copula_rho` above 0, the five stage outcomes of a run are drawn from an exchangeable copula with correlation $\rho$: stage $k$ occurs when $u_k < p_{i,k}$. Each stage probability stays as it is; the stages only occur together more often. The run's likelihood is then

$$P_i(\text{Incident}) = \int \varphi(z) \prod_{k=1}^5 \Phi\left(\frac{\Phi^{-1}(p_{i,k}) - \sqrt{\rho}\,z}{\sqrt{1-\rho}}\right) dz$$

A second, separate mechanism is the common-cause failure factor `ccf_beta`: with that probability, one shared shock weakens all controls of a run at once.

### 3. Saltelli-Jansen Variance Decomposition

Parameter sensitivities are evaluated using first-order ($S_i$) and total-effect ($S_{Ti}$) Sobol indices:

$$S_i = \frac{\text{Var}_{X_i}\left(E_{\mathbf{X}_{\sim i}}[Y \mid X_i]\right)}{\text{Var}(Y)}$$

$$S_{Ti} = 1 - \frac{\text{Var}_{\mathbf{X}_{\sim i}}\left(E_{X_i}[Y \mid \mathbf{X}_{\sim i}]\right)}{\text{Var}(Y)} = \frac{E_{\mathbf{X}_{\sim i}}\left[\text{Var}_{X_i}(Y \mid \mathbf{X}_{\sim i})\right]}{\text{Var}(Y)}$$

The total effect index $S_{Ti}$ quantifies the contribution of variable $X_i$ including all interaction terms of any order. The indices need independent inputs, so they are refused for a model with `ccf_beta` above 0.

## Installation

```bash
git clone https://gitlab.com/jk9576/pra-containment.git
cd pra-containment
pip install -e .
```

## CLI Usage

```bash
pra-containment compare
```

```
=== Multi-Stage PRA Simulation (20,000 runs per configuration) ===
----------------------------------------------------------------------------------------
Configuration              Incidents    Rate       95% CI                 Rel. Reduction 
----------------------------------------------------------------------------------------
Weak Controls              496           2.480%    [2.273%, 2.705%]          0.0%
Network Isolation Only     332           1.660%    [1.492%, 1.847%]         33.1%
Monitoring Only            226           1.130%    [0.993%, 1.286%]         54.4%
Layered Controls           70            0.350%    [0.277%, 0.442%]         85.9%
----------------------------------------------------------------------------------------
```

Intervals are Wilson score intervals. Add `--ccf 0.3` for common-cause shocks or `--rho 0.5` for copula dependence between stages: the layered configuration then goes from 0.350% to 1.330% or 5.195%, and its advantage over weak controls shrinks from 85.9% to 55.1% or 59.7%.

```bash
pra-containment sensitivity --config weak
```

```
=== Global Sobol Sensitivity (Saltelli-Jansen Estimator): Weak Controls ===
-----------------------------------------------------------------
Variable                     First-Order S_i    Total-Effect S_Ti 
-----------------------------------------------------------------
capability                        0.68551           0.76210
monitoring_weakness               0.08955           0.10534
credential_weakness               0.04204           0.05866
reward_pressure                   0.04652           0.04747
task_difficulty                   0.03613           0.03888
isolation_weakness                0.02240           0.02546
authorization_weakness            0.00847           0.00670
-----------------------------------------------------------------
```

Both commands take `--runs` and `--seed`, and also work as `python3 -m pra_containment.cli ...` from the project directory.

## Running Tests

```bash
python3 -W error -m unittest discover tests
```

## License

MIT License. See LICENSE for details.
