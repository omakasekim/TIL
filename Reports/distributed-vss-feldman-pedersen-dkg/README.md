# Verifiable Secret Sharing (Feldman VSS) & Pedersen Distributed Key Generation (DKG)

> **Level:** PhD Year 4

## 1. Technical Overview

Threshold cryptography and decentralized custody protocols require generating a shared secret key $S$ and joint public key $Y = g^S \bmod p$ across $n$ participants without any trusted dealer ever knowing $S$, while tolerating up to $t-1$ Byzantine participants who may distribute corrupted shares:

- **Feldman Verifiable Secret Sharing (VSS):** A dealer commits to a degree-$(t-1)$ polynomial $f(x) = \sum_{k=0}^{t-1} a_k x^k \in \mathbb{Z}_q[x]$ over a 128-bit safe-prime subgroup $\mathbb{G}_q \subset \mathbb{Z}_p^*$ ($p = 2q + 1$) by publishing $C_k = g^{a_k} \bmod p$. Any participant $j$ non-interactively verifies their share $s_j = f(j)$ via $g^{s_j} \equiv \prod_{k=0}^{t-1} C_k^{j^k} \pmod p$.
- **Pedersen VSS (Information-Theoretically Hiding):** Pairs $f(x)$ with a blinding polynomial $r(x)$ using an independent hash-to-group generator $h \in \mathbb{G}_q$ (with unknown $\log_g h$), publishing $C_k = g^{a_k} h^{b_k} \bmod p$ so commitments reveal zero Shannon information about $f(0)$.
- **Byzantine-Tolerant Pedersen DKG:** Every participant $i \in \{1,\dots,n\}$ runs a parallel Pedersen VSS instance. Participants verify all received shares $(s_{i,j}, r_{i,j})$, broadcast complaints to disqualify Byzantine dealers, aggregate the qualified set `QUAL`, and derive $Y = \prod_{i \in \text{QUAL}} g^{a_{i,0}} \bmod p$. Any $t$ participants can reconstruct $S = \sum_{i \in \text{QUAL}} a_{i,0} \bmod q$ via Lagrange interpolation satisfying $g^S \equiv Y \pmod p$.

```mermaid
flowchart LR
    A["n Participants Deal (f_i, r_i) + Pedersen Commits"] --> B["All-to-All Share Verification"]
    B --> C{"g^s_ij * h^r_ij == Prod C_ik^(j^k)?"}
    C -- "No" --> D["Complaint & Disqualify Byzantine Dealer"]
    C -- "Yes" --> E["Include Dealer in QUAL"]
    E --> F["Joint Public Key Y = Prod_{i in QUAL} g^a_i0"]
    F --> G["Any t Shares Reconstruct S via Lagrange"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/distributed-vss-feldman-pedersen-dkg/poc.py
python3 -W error -m unittest discover -s Reports/distributed-vss-feldman-pedersen-dkg -v
```

---

## 3. Benchmark Results & Visual Analysis

Measured over a deterministic 128-bit safe-prime subgroup $\mathbb{G}_q \subset \mathbb{Z}_p^*$ with 1 Byzantine dealer injected per committee (100% caught and disqualified, $g^S \equiv Y \pmod p$ verified for every committee):

| Committee $(t, n)$ | `QUAL` Size | Deal & Commit (ms) | Verify & Disqualify (ms) | Lagrange Reconstruct (ms) | Feldman Verify (ms) | Pedersen Verify (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| $(3, 5)$ | 4 | 0.54 | 0.64 | 0.006 | 0.075 | 0.155 |
| $(5, 9)$ | 8 | 1.52 | 2.38 | 0.007 | 0.147 | 0.296 |
| $(7, 13)$ | 12 | 3.06 | 5.79 | 0.013 | 0.272 | 0.481 |
| $(9, 17)$ | 16 | 5.13 | 11.97 | 0.021 | 0.468 | 0.749 |

Pedersen VSS adds roughly **1.6x–2.1x** verification cost over Feldman VSS due to the second generator exponentiation $h^{r_j}$, while full DKG verification scales as $O(n^2 t)$ group operations (11.97 ms for a 17-node committee).

![DKG Phase Latency](charts/dkg_phase_latency.svg)

![VSS vs Pedersen Overhead](charts/vss_vs_pedersen_overhead.svg)
