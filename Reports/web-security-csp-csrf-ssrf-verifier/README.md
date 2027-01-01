# Web Security: CSP Level 3, CSRF & SSRF Defense-in-Depth Verifier

> **Level:** Undergraduate Year 4 (Computer Science)

## 1. Technical Overview

Modern web applications face three high-severity OWASP vulnerability classes that require layered protocol and policy enforcement:

1. **Content-Security-Policy (CSP Level 3):** Mitigates Cross-Site Scripting (XSS) by replacing fragile host allowlists with cryptographic `'nonce-<val>'` tokens and `'strict-dynamic'`, which automatically ignores `'unsafe-inline'` and blocks parser-inserted unauthenticated scripts.
2. **Cross-Site Request Forgery (CSRF) Defense:** Combines `SameSite=Lax/Strict` cookie isolation, `Origin` header validation, and constant-time HMAC Synchronizer Token verification on state-changing HTTP methods (`POST`, `PUT`, `DELETE`).
3. **Server-Side Request Forgery (SSRF) Prevention:** Validates both URL syntax and all DNS-resolved IP addresses, rejecting non-HTTP(S) schemes (`file://`), embedded credentials, loopback/RFC1918/link-local cloud metadata (`169.254.169.254`), carrier-grade NAT (`100.64.0.0/10`), decimal/hex/octal/short IPv4 spellings (`2130706433`, `0x7f000001`, `0177.0.0.1`, `127.1`), IPv6-mapped IPv4 (`::ffff:127.0.0.1`), and dual-record DNS rebinding. The caller resolves the name and passes the addresses; a name without any is rejected.

```mermaid
flowchart LR
    Req["Incoming / Outbound HTTP Flow"] --> CSP["CSP3 Engine\n(Nonce + strict-dynamic)"]
    Req --> CSRF["CSRF Verifier\n(SameSite + Origin + HMAC Token)"]
    Req --> SSRF["SSRF Validator\n(Scheme + IP Canonicalizer + DNS Check)"]
    CSP --> Dec["Allow / Block Audit Decision"]
    CSRF --> Dec
    SSRF --> Dec
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements `CSPEvaluator`, `CSRFVerifier`, and `SSRFValidator` and evaluates them across 21 benign and adversarial payloads (inline XSS, forged CSRF tokens, cross-origin POSTs, decimal/hex/IPv6-mapped loopback, cloud metadata, and DNS rebinding).
- [`test_poc.py`](test_poc.py): Unit-tests strict CSP3 nonce overrides, CSRF constant-time token/origin/SameSite enforcement, and SSRF IP obfuscation blocking.

```bash
uv run --python 3.12 python -W error Reports/web-security-csp-csrf-ssrf-verifier/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/web-security-csp-csrf-ssrf-verifier -v
```

---

## 3. Benchmark Results & Visual Analysis

| Defense Engine | Attacks Blocked | Benign Allowed | Overall Accuracy |
| :--- | ---: | ---: | ---: |
| CSP Level 3 (`nonce` + `strict-dynamic`) | 3 / 3 | 2 / 2 | **100.0%** |
| Weak CSP Baseline (`'unsafe-inline'`) | 0 / 1 | — | 0.0% |
| CSRF Verifier (Token + Origin + SameSite) | 4 / 4 | 2 / 2 | **100.0%** |
| SSRF Validator (URL + IP + DNS Rebinding) | 9 / 9 | 1 / 1 | **100.0%** |

![Web Security Verification Results](charts/web_security_verification.svg)

![OWASP Detection Accuracy](charts/owasp_detection_accuracy.svg)
