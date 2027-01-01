# Graduate Systems Security & Applied Cryptography: Side-Channels, Merkle Proofs & Threshold Sharing

> **Level:** Master's Year 1

## 1. Technical Overview

1. **Timing Side-Channel Leakage Detection (`dudect` Welch's t-test):** Empirically compares early-exit byte equality against constant-time comparison (`hmac.compare_digest`). A Welch `|t|`-statistic above `4.5` rejects the null hypothesis of equal timing distributions with high confidence.
2. **Merkle Audit Trees (`O(log N)` Proofs):** Domain-separated leaf (`0x00 || data`) and internal node (`0x01 || L || R`) SHA-256 hashing prevents second-preimage attacks and provides logarithmic inclusion proofs. The tree is the one of RFC 6962: an unpaired node moves up unchanged, so repeating the last leaf changes the root.
3. **Shamir `(k, n)` Threshold Secret Sharing:** Evaluates a degree `k-1` polynomial over the Mersenne prime field `GF(2^61 - 1)` and recovers the secret via exact Lagrange interpolation from any `k` shares while `k-1` shares remain information-theoretically uninformative. Coefficients come from the operating system's random source; a fixed seed is for tests only.

```mermaid
flowchart LR
    S["Secret S"] --> P["Poly f(x) mod (2^61 - 1)"]
    P --> S1["Share 1"] & S2["Share 2"] & S3["Share 3"] & S4["Share 4"] & S5["Share 5"]
    S1 & S3 & S5 --> L["Lagrange Interpolation (k=3)"] --> R["Exact Secret S"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/systems-security-cryptography/poc.py
python3 -W error -m unittest discover -s Reports/systems-security-cryptography -v
```

---

## 3. Benchmark Results & Visual Analysis

| Security Primitive | Measurement | Verdict |
| :--- | :--- | :--- |
| Variable-Time Byte Equality | Welch `\|t\| = 735.07` (threshold `4.5`) | **Timing Leak Confirmed** |
| Constant-Time Equality | Welch `\|t\| = 1.02` (threshold `4.5`) | **No Measurable Leak** |
| Merkle Inclusion Proof (`N = 4,096`) | `384 bytes` (12 sibling hashes) | `O(log N)` verified |
| Shamir `(3, 5)` over `GF(2^61 - 1)` | Exact recovery on any 3 shares | Verified |

![Timing Side-Channel Welch t-test](charts/timing_sidechannel_ttest.svg)

![Merkle Proof Scaling](charts/merkle_proof_scaling.svg)
