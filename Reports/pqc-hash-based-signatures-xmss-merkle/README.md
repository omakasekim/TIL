# Post-Quantum Hash-Based Signatures (XMSS / WOTS+ / Merkle)

> **Level:** PhD Year 2

## 1. Technical Overview

**XMSS** (RFC 8391) provides post-quantum digital signatures whose security relies solely on minimal hash-function assumptions (second-preimage resistance and PRF security of SHA-256), with zero algebraic or lattice assumptions:

- **WOTS+ (Winternitz One-Time Signature Plus):** Encodes the randomized message digest plus Winternitz checksum into base-$w$ digits ($w \in \{4, 16\}$) and advances secret chains with ADRS-keyed bitmasks $F(K, X \oplus \text{BM})$ to defend against multi-target preimage attacks.
- **L-Tree & Merkle Tree:** Compresses the $L$ WOTS+ public key chains into a single leaf digest via an unbalanced binary L-tree, then builds a height-$h$ Merkle tree authenticating $2^h$ one-time signing keys under one compact root public key.
- **Stateful Leaf Enforcement:** Strictly increments the leaf index on every signature and raises an error upon exhaustion to prevent catastrophic one-time key reuse.

```mermaid
flowchart TD
    Msg["Message + Randomized Digest (r, idx)"] --> BaseW["Base-w + Checksum Encoding"]
    BaseW --> WOTS["WOTS+ Bitmask-Keyed Hash Chains"]
    WOTS --> LTree["L-Tree Leaf Compression"]
    LTree --> Merkle["Merkle Authentication Path (Height h)"]
    Merkle --> Root{"Recovered Root == Public Key Root?"}
    Root -->|"Yes"| Valid["Signature Valid"]
    Root -->|"No"| Invalid["Reject Forgery"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/pqc-hash-based-signatures-xmss-merkle/poc.py
python3 -W error -m unittest discover -s Reports/pqc-hash-based-signatures-xmss-merkle -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Merkle Tree Height Scaling ($w = 16$, 128-bit Security Parameter)

| Tree Height ($h$) | Max Signatures ($2^h$) | Sig Size (Bytes) | KeyGen Hashes | Sign Hashes | Verify Hashes | KeyGen (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2 | 4 | 612 | 6996 | 802 | 955 | 4.09 |
| 3 | 8 | 628 | 13996 | 937 | 824 | 7.67 |
| 4 | 16 | 644 | 27996 | 802 | 963 | 15.34 |
| 5 | 32 | 660 | 55996 | 802 | 967 | 30.86 |

### 3.2 Winternitz Parameter Space-Time Tradeoff ($h = 3$)

| Parameter ($w$) | WOTS+ Chains | Sig Size (Bytes) | Sign Hashes | Verify Hashes | KeyGen Hashes |
| :--- | ---: | ---: | ---: | ---: | ---: |
| 4 | 68 | 1156 | 322 | 641 | 7612 |
| 16 | 35 | 628 | 937 | 824 | 13996 |

![XMSS Tree Height Scaling](charts/xmss_tree_height_scaling.svg)

![WOTS+ Winternitz Tradeoff](charts/xmss_wots_tradeoff.svg)
