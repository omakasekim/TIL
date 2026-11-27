# Modern Cryptography: Pure-Python AES-128-GCM (AEAD) & RSA-OAEP (SHA-256)

> **Level:** Undergraduate Year 3 (Computer Science)

## Overview

Real-world secure transport protocols (such as TLS 1.3) combine asymmetric key encapsulation with symmetric Authenticated Encryption with Associated Data (AEAD). This module implements FIPS-197 AES-128 from scratch (verified against the official Appendix B test vector), NIST SP 800-38D AES-128-GCM using CTR-mode encryption and $\text{GF}(2^{128})$ GHASH polynomial authentication with constant-time tag comparison, and PKCS#1 v2.2 RSA-OAEP with SHA-256 MGF1 padding and Miller-Rabin prime generation.

## Architecture

```mermaid
flowchart LR
    subgraph Hybrid["Hybrid Encryption Flow"]
        Key["16B AES Session Key"] --> OAEP["RSA-OAEP (SHA-256 MGF1) Key Wrap"]
        Plain["Plaintext + AAD"] --> CTR["AES-128-CTR Keystream"]
        CTR --> CT["Ciphertext"]
        CT --> GHASH["GF(2^128) GHASH + J0 Mask"]
        GHASH --> Tag["128-bit Auth Tag"]
    end
```

## Measured Benchmarks

Run `python3 poc.py` to reproduce the exact metrics and regenerate the charts.

### Pure-Python AES-128-GCM Encrypt + Decrypt Latency (FIPS-197 Vector Verified)

| Payload Size (bytes) | Round-Trip Latency (ms) |
|---:|---:|
| 64 | 0.426 |
| 256 | 1.128 |
| 1,024 | 4.016 |
| 2,048 | 7.911 |

### RSA-OAEP (SHA-256) 16-Byte Session Key Wrap

| Modulus Size | Encrypt (`e=65537`) (ms) | Decrypt (`d`) (ms) | Decrypt / Encrypt Ratio |
|---|---:|---:|---:|
| RSA-768 | 0.069 | 1.213 | 17.6x |
| RSA-1024 | 0.068 | 2.715 | 39.9x |

## Visualizations

![Pure-Python AES-128-GCM Encrypt+Decrypt Latency](charts/aes_gcm_scaling.svg)

![RSA-OAEP (SHA-256) 16-Byte Key Wrap Latency](charts/rsa_oaep_latency.svg)

## Key Takeaways

- **AES-128-GCM** scales linearly with payload size (`0.426 ms -> 7.911 ms` from 64B to 2 KiB) while rejecting any single-bit ciphertext or AAD modification in constant time via `hmac.compare_digest`.
- **RSA-OAEP** uses a small public exponent (`e = 65537`), making public-key encapsulation nearly `40x` faster than private-key decryption at 1024 bits (`0.068 ms` vs. `2.715 ms`), and randomizes every ciphertext via MGF1 masking.

## Verification

```bash
python3 Reports/cryptography-aes-gcm-rsa-oaep/poc.py
python3 -m unittest discover -s Reports/cryptography-aes-gcm-rsa-oaep -p "test_*.py"
```
