# MEV-Resistant Threshold-Encrypted Mempool (Shamir Sharing & Blind Ordering)

> **Level:** PhD Year 5

## 1. Technical Overview

In public plaintext mempools, adversarial block builders inspect pending decentralized exchange (AMM) swaps and insert **front-run + back-run sandwich attacks**, extracting **Maximal Extractable Value (MEV)** directly from user slippage. A **Threshold-Encrypted Mempool** eliminates order-flow visibility prior to block finalization:

- **$(t, n)$ Shamir Threshold Committee over $\mathbb{F}_{2^{61}-1}$:** A dealer splits each epoch's decryption key among the committee using a degree-$(t-1)$ polynomial over the Mersenne prime field $P = 2^{61}-1$, publishing hash commitments to every validator's share to detect Byzantine decryption shares. A share sent twice counts once.
- **Commit-Then-Decrypt Pipeline:** Users encrypt swap payloads under the epoch key. The proposer commits an immutable ordering over opaque ciphertexts without knowing trade direction or slippage bounds.
- **Post-Finalization Lagrange Reconstruction:** Once the block order is finalized, any $t$ honest validators broadcast their partial shares; Lagrange interpolation at $x = 0$ reconstructs the epoch key and deterministically decrypts the committed batch.
- **Limits of this model:** The dealer is trusted (no distributed key generation is run), and the epoch key is symmetric, so anyone who can encrypt could also decrypt. A real deployment needs a DKG and public-key threshold encryption. The builder here only attacks swaps it can read; it does not guess at hidden ones.

```mermaid
flowchart LR
    USER["Users Encrypt Swaps (Epoch Threshold Key)"] --> POOL["Encrypted Mempool (Opaque Ciphertexts)"]
    POOL --> PROP["Block Proposer Commits Blind Ordering"]
    PROP --> COMM["(t, n) Validator Committee Broadcasts t Shares"]
    COMM --> VER["Verify Share Commitments + Lagrange Interpolate f(0)"]
    VER --> EXEC["Deterministic AMM Execution (0 Sandwich MEV)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/distributed-mev-encrypted-mempool-threshold/poc.py
python3 -W error -m unittest discover -s Reports/distributed-mev-encrypted-mempool-threshold -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Sandwich MEV Extraction on Constant-Product AMM (20 Victim Swaps / Block)

| User Slippage Tolerance | Plaintext Mempool MEV (USDC) | Plaintext Victim Loss (USDC) | Threshold-Encrypted MEV (USDC) |
| :--- | ---: | ---: | ---: |
| `50 bps` | `$2,407.36` | `$2,345.60` | `$0.00` |
| `100 bps` | `$4,798.40` | `$4,675.52` | `$0.00` |
| `200 bps` | `$9,532.11` | `$9,288.86` | `$0.00` |
| `300 bps` | `$13,772.35` | `$13,416.96` | `$0.00` |

### 3.2 Threshold Reconstruction & 50-Tx Batch Decryption Latency

| Committee $(t, n)$ | Lagrange Reconstruct (ms) | Batch Decrypt 50 Tx (ms) | Total Overhead (ms) |
| :--- | ---: | ---: | ---: |
| `(3, 5)` | `0.015` | `0.058` | `0.074` |
| `(5, 8)` | `0.042` | `0.056` | `0.098` |
| `(7, 11)` | `0.062` | `0.056` | `0.118` |
| `(11, 16)` | `0.103` | `0.054` | `0.157` |
| `(15, 22)` | `0.154` | `0.055` | `0.209` |

- **MEV Elimination at Sub-Millisecond Cost:** The same builder runs on both mempools. It extracts `$13,772.35` per block at `300 bps` slippage from readable swaps and nothing from ciphertexts, while decryption adds only `0.209 ms` of cryptographic overhead for a `(15, 22)` committee decrypting 50 transactions.

![MEV Extraction Comparison](charts/mev_extraction_comparison.svg)

![Threshold Decryption Latency](charts/threshold_decryption_latency.svg)
