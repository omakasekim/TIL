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

- [`poc.py`](poc.py): Implements exact speculative rejection sampling (`speculative_single_token_step`), empirically verifies distribution equivalence against true $p(x)$ over 12,000 draws (measuring Total Variation Distance and theoretical acceptance rate $\alpha = \sum_x \min(p(x), q(x))$), and sweeps net wall-clock speedup across alignment $\alpha \in \{0.50, 0.70, 0.85, 0.95\}$ and lookahead $\gamma \in \{1..8\}$ (draft/target cost ratio $c = 0.08$).
- [`test_poc.py`](test_poc.py): Verifies Total Variation Distance `< 0.02`, measured $\alpha$ matching theoretical $\sum \min(p, q)$, and `> 3×` speedup at high alignment.

```bash
uv run --python 3.12 python -W error Reports/ml-systems-speculative-decoding/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/ml-systems-speculative-decoding -v
```

---

## 3. Benchmark Results & Visual Analysis

### Lossless Distribution Equivalence (12,000 Samples)

- **Total Variation Distance (TVD):** `0.0073`
- **Acceptance Rate ($\alpha$):** Measured `0.8203` vs. Theoretical `0.8200`

### Net Wall-Clock Speedup Sweep (Draft/Target Cost Ratio $c = 0.08$)

| Alignment ($\alpha$) | $\gamma=1$ | $\gamma=2$ | $\gamma=3$ | $\gamma=4$ | $\gamma=5$ | $\gamma=6$ | $\gamma=8$ |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `alpha=0.50` | 1.40× | **1.53×** | 1.51× | 1.50× | 1.39× | 1.30× | 1.20× |
| `alpha=0.70` | 1.59× | 1.92× | 2.03× | 2.09× | **2.12×** | 2.02× | 1.97× |
| `alpha=0.85` | 1.74× | 2.21× | 2.59× | 2.76× | 2.96× | 2.96× | **3.16×** |
| `alpha=0.95` | 1.81× | 2.45× | 3.00× | 3.39× | 3.76× | 4.05× | **4.45×** |

Notice how low alignment (`alpha=0.50`) peaks early at $\gamma = 2$ (`1.53×`) because larger $\gamma$ wastes draft compute on rejected suffixes, whereas strong alignment (`alpha=0.95`) scales smoothly up to **4.45×** lossless speedup at $\gamma = 8$.

![Speculative Decoding Speedup](charts/speculative_decoding_speedup.svg)

![Lossless Distribution Equivalence](charts/speculative_distribution_equivalence.svg)
