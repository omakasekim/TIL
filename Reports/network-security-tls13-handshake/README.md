# Network Security: TLS 1.3 (RFC 8446) Handshake & HKDF Key Schedule

> **Level:** Undergraduate Year 4 (Computer Science)

## 1. Technical Overview

TLS 1.3 (RFC 8446) overhauls the TLS handshake to cut connection setup latency in half, enforce forward secrecy on every session, and close downgrade vulnerabilities:

1. **1-RTT Ephemeral Key Exchange:** The client sends its `ClientHello` along with an ephemeral Diffie–Hellman `key_share` on flight 1. The server immediately computes the shared secret, derives Handshake Traffic Keys via **HKDF-Extract / HKDF-Expand-Label**, and responds with `ServerHello`, encrypted extensions, and `Finished` MAC in a single round trip.
2. **Structured Key Schedule:** Separates `Early Secret` (PSK/0-RTT), `Handshake Secret` (ephemeral DHE), and `Master Secret` (application traffic keys) bound cryptographically to the running SHA-256 handshake transcript hash.
3. **Downgrade Sentinel Protection:** RFC 8446 §4.1.3 embeds a fixed 8-byte sentinel (`DOWNGRD\x01`) in the last 8 bytes of `ServerHello.random` when negotiating TLS 1.2, allowing TLS 1.3 clients to detect active MITM downgrade attacks.

```mermaid
sequenceDiagram
    participant C as Client
    participant S as Server
    C->>S: ClientHello + Ephemeral DH KeyShare (Flight 1)
    Note over S: Compute DH Shared Secret<br/>HKDF -> Handshake & App Keys
    S->>C: ServerHello + KeyShare + {Server Finished MAC}
    Note over C: Verify Downgrade Sentinel & Server Finished<br/>Derive App Traffic Keys
    C->>S: {Client Finished MAC} + 1-RTT Encrypted App Data
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements ephemeral DHE over a 256-bit safe prime ($2^{256} - 36113$, a toy size for finite-field DH), RFC 8446 `hkdf_extract`, `hkdf_expand`, `hkdf_expand_label`, `derive_secret`, full bidirectional `Finished` HMAC verification, downgrade sentinel detection, and TTFB latency comparison across TLS 1.2 (2-RTT), TLS 1.3 (1-RTT), and TLS 1.3 PSK (0-RTT).
- [`test_poc.py`](test_poc.py): Checks the key schedule against the RFC 8448 trace and HKDF against RFC 5869, and verifies shared-secret agreement, bidirectional `Finished` MAC validation, distinct directional AES-128 keys, deterministic HKDF derivation, and downgrade detection.

```bash
uv run --python 3.12 python -W error Reports/network-security-tls13-handshake/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/network-security-tls13-handshake -v
```

---

## 3. Benchmark Results & Visual Analysis

Measured average pure-Python DHE + full HKDF key schedule compute time: **0.36 ms** (20 live handshakes; downgrade sentinel verified: `True`). The latencies below are computed, not measured on a network: round trips times RTT, plus that compute time. TLS 1.2 is assumed to need 1.4x the compute and PSK resumption 0.5x.

| Network RTT | TLS 1.2 (2-RTT + TCP) | TLS 1.3 (1-RTT + TCP) | TLS 1.3 PSK (0-RTT + TCP) | TLS 1.3 Savings vs. 1.2 |
| :--- | ---: | ---: | ---: | ---: |
| 5 ms | 15.50 ms | 10.36 ms | **5.18 ms** | −33.2% |
| 25 ms | 75.50 ms | 50.36 ms | **25.18 ms** | −33.3% |
| 50 ms | 150.50 ms | 100.36 ms | **50.18 ms** | −33.3% |
| 100 ms | 300.50 ms | 200.36 ms | **100.18 ms** | −33.3% |
| 200 ms | 600.50 ms | 400.36 ms | **200.18 ms** | −33.3% |

![TLS Handshake Latency Scaling](charts/tls_handshake_latency.svg)

![TLS RTT Comparison](charts/tls_rtt_comparison.svg)
