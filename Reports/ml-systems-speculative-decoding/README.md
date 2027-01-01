# ML Systems: Lossless Speculative Decoding via Rejection Sampling

> **Level:** Master's Year 2

## 1. Technical Overview

Autoregressive LLM decoding is heavily **memory-bandwidth bound**: generating a single token requires streaming the entire multi-gigabyte target model weights from HBM into compute units, leaving tensor cores underutilized. Because verifying $\gamma$ tokens in parallel costs nearly the same HBM read bandwidth as generating 1 token, **Speculative Decoding** (Leviathan et al. / Chen et al.) accelerates inference with **zero degradation in output quality**:

1. **Draft Phase:** A fast, small draft model $q(x)$ autoregressively proposes $\gamma$ candidate tokens $x_1, \dots, x_\gamma$.
2. **Parallel Target Verification:** The large target model $p(x)$ evaluates $p(x_1), \dots, p(x_{\gamma+1})$ in a single batched forward pass.
3. **Modified Rejection Sampling:** Each drafted token $x_i$ is accepted with probability $\min\!\left(1, \frac{p(x_i)}{q(x_i)}\right)$. On the first rejection, a replacement token is sampled from the normalized residual distribution $\text{norm}(\max(0, p(x) - q(x)))$. If all $\gamma$ tokens are accepted, a bonus token is drawn from $p(x_{\gamma+1})$. This guarantees the emitted token distribution is **mathematically identical** to sampling directly from $p(x)$.

```mermaid
flowchart LR
    Draft["Small Draft Model q(x): Propose gamma Tokens"] --> Verify["Large Target Model p(x): 1 Parallel Forward Pass"]
    Verify --> Accept{"Accept x_i w.p. min(1, p/q)?"}
    Accept -->|"All gamma Accepted"| Bonus["Emit gamma + 1 Bonus Token"]
    Accept -->|"Reject at i"| Resample["Sample Residual norm(max(0, p - q))"]
    Bonus --> Exact["Exact Target Distribution p(x)"]
    Resample --> Exact
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements exact speculative rejection sampling for one position (`speculative_single_token_step`) and for a full $\gamma$-token step with resampling and bonus token on bigram models (`speculative_decode_step`), empirically verifies distribution equivalence against true $p(x)$ over 12,000 draws (measuring Total Variation Distance and theoretical acceptance rate $\alpha = \sum_x \min(p(x), q(x))$), and computes the speedup under a cost model across alignment $\alpha \in \{0.50, 0.70, 0.85, 0.95\}$ and lookahead $\gamma \in \{1..8\}$ (draft/target cost ratio $c = 0.08$). No language model is run or timed.
- [`test_poc.py`](test_poc.py): Verifies Total Variation Distance `< 0.02`, measured $\alpha$ matching theoretical $\sum \min(p, q)$, three-token sequences from the full step matching the exact joint distribution, the closed-form speedup against the simulation, and `> 3×` speedup at high alignment.

```bash
uv run --python 3.12 python -W error Reports/ml-systems-speculative-decoding/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/ml-systems-speculative-decoding -v
```

---

## 3. Benchmark Results & Visual Analysis

### Lossless Distribution Equivalence (12,000 Samples)

- **Total Variation Distance (TVD):** `0.0073`
- **Acceptance Rate ($\alpha$):** Measured `0.8203` vs. Theoretical `0.8200`

### Modeled Speedup Sweep (Draft/Target Cost Ratio $c = 0.08$)

Each value is the exact expectation $\frac{1 + \alpha + \dots + \alpha^\gamma}{1 + c\gamma}$: expected tokens per step over the cost of one step, where one target pass costs 1 and one draft token costs $c$. `poc.py` also prints a 1,200-step simulation of the same model, which agrees within sampling noise.

| Alignment ($\alpha$) | $\gamma=1$ | $\gamma=2$ | $\gamma=3$ | $\gamma=4$ | $\gamma=5$ | $\gamma=6$ | $\gamma=8$ |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `alpha=0.50` | 1.39× | 1.51× | **1.51×** | 1.47× | 1.41× | 1.34× | 1.22× |
| `alpha=0.70` | 1.57× | 1.89× | 2.04× | 2.10× | **2.10×** | 2.07× | 1.95× |
| `alpha=0.85` | 1.71× | 2.22× | 2.57× | 2.81× | 2.97× | 3.06× | **3.12×** |
| `alpha=0.95` | 1.81× | 2.46× | 2.99× | 3.43× | 3.78× | 4.08× | **4.51×** |

Low alignment (`alpha=0.50`) peaks early at $\gamma = 3$ (`1.512×`, just ahead of `1.509×` at $\gamma = 2$) because larger $\gamma$ wastes draft compute on rejected suffixes, whereas strong alignment (`alpha=0.95`) still gains at $\gamma = 8$, with a modeled **4.51×**.

![Speculative Decoding Speedup](charts/speculative_decoding_speedup.svg)

![Lossless Distribution Equivalence](charts/speculative_distribution_equivalence.svg)
