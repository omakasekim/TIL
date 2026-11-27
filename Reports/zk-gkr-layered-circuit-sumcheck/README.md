# GKR Protocol: Layered Arithmetic Circuits & Interactive Sumcheck

> **Level:** PhD Year 4

## 1. Technical Overview

The Goldwasser-Kalai-Rothblum (GKR) protocol enables succinct delegation of layered arithmetic circuits without committing to intermediate witness wires:

- **Multilinear Extension (MLE) Encoding:** Each circuit layer's gate values $V_i: \{0,1\}^{k_i} \to \mathbb{F}_p$ (over $p = 2^{31} - 1$) are extended to unique multilinear polynomials $\widetilde{V}_i$, linked across layers by the wiring identity:
  $$\widetilde{V}_i(r_a) = \sum_{b, c \in \{0,1\}^{k_{i+1}}} \widetilde{\text{add}}_i(r_a, b, c)\bigl(\widetilde{V}_{i+1}(b) + \widetilde{V}_{i+1}(c)\bigr) + \widetilde{\text{mul}}_i(r_a, b, c)\,\widetilde{V}_{i+1}(b)\widetilde{V}_{i+1}(c)$$
- **Layer-by-Layer Sumcheck & 2-to-1 Random Linear Folding:** At each layer, a $2k_{i+1}$-round degree-2 sumcheck reduces the claim $\widetilde{V}_i(r_a)$ to two evaluations $\widetilde{V}_{i+1}(b^*)$ and $\widetilde{V}_{i+1}(c^*)$. Combining them via a random challenge $\alpha_{i+1}$ into $\widetilde{V}_{i+1}(b^*) + \alpha_{i+1}\widetilde{V}_{i+1}(c^*)$ prevents exponential blowup across depth $d$.
- **Input-Only Verifier Oracle:** After $d$ layers, the verifier checks the final combined claim directly against the input MLE $\widetilde{V}_d$ without evaluating any interior gates.

```mermaid
flowchart LR
    A["Output Claim V_0(r_0)"] --> B["Layer 0 Sumcheck (2 log W rounds)"]
    B --> C["Random Fold V_1(b*) + alpha*V_1(c*)"]
    C --> D["Layer 1..d-1 Sumchecks"]
    D --> E["Direct Input MLE Check V_d(b*, c*)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/zk-gkr-layered-circuit-sumcheck/poc.py
python3 -W error -m unittest discover -s Reports/zk-gkr-layered-circuit-sumcheck -v
```

---

## 3. Benchmark Results & Visual Analysis

Measured over $\mathbb{F}_{2^{31}-1}$ across layered ADD/MUL circuits of depth $d \in \{2, 3, 4, 5\}$ and width $W \in \{8, 16\}$:

| Circuit Config | Total Gates (`d*W`) | Prover (ms) | Verifier (ms) | Proof Elements (`O(d log W)`) | Tampered Output Rejected |
| :--- | ---: | ---: | ---: | ---: | :---: |
| `d=2, W=8` | 16 | 0.19 | **0.06** | 40 | Yes |
| `d=3, W=8` | 24 | 0.24 | **0.08** | 60 | Yes |
| `d=4, W=8` | 32 | 0.31 | **0.10** | 80 | Yes |
| `d=5, W=8` | 40 | 0.39 | **0.13** | 100 | Yes |
| `d=4, W=16` | 64 | 1.01 | **0.20** | 104 | Yes |

Doubling layer width from `W=8` to `W=16` at `d=4` doubles the gate count (`32 -> 64`) while increasing proof size by only **30%** (`80 -> 104` field elements), matching $O(d \log W)$ communication complexity.

![GKR Prover vs Verifier Time](charts/gkr_prover_verifier_time.svg)

![GKR Proof Size vs Circuit](charts/gkr_proof_size_vs_circuit.svg)
