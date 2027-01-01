# jwt-audit-toolkit

Offline JSON Web Token (JWT) debugger and security vulnerability scanner.

## Overview

JSON Web Tokens are widely used for API authentication and microservice authorization. However, flawed implementations frequently suffer from algorithm confusion vulnerabilities (e.g., accepting `alg: none`), expired token acceptance, or signature verification bypasses.

`jwt-audit-toolkit` inspects tokens locally without network calls, decoding headers and claims while flagging known vulnerability patterns.

## Features

- Algorithm Confusion Detection: Flags insecure `none` algorithm declarations, a missing or malformed `alg`, and the prohibited SHA-1 schemes (`HS1`, `RS1`).
- Signature Checks: Flags a missing or wrong-length HMAC signature, and an HMAC signature that verifies with one of a short built-in list of common secrets (`secret`, `your-256-bit-secret`, ...). A secret that is not on the list is not proof of a strong one.
- Expiration Claim Analysis: Checks `exp`, `nbf` and `iat` against the current time, and flags values that are not finite numbers.
- Strict Decoding: Segments must be unpadded base64url (RFC 7515); a token with stray characters is rejected, not silently cleaned up.
- Offline Parsing: Decodes and formats headers and payload bodies without sending sensitive tokens over the network.
- Zero Dependencies: Uses standard `base64` and `json` modules.

## Installation

```bash
git clone https://gitlab.com/jk9576/jwt-audit-toolkit.git
cd jwt-audit-toolkit
pip install -e .
```

## CLI Usage

```bash
jwt-audit eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6IkFsaWNlIiwiaWF0IjoxNTE2MjM5MDIyfQ.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c
```

Sample Output:

```
=== JWT Header ===
{
  "alg": "HS256",
  "typ": "JWT"
}

=== JWT Payload ===
{
  "sub": "1234567890",
  "name": "Alice",
  "iat": 1516239022
}

Expired: False
None Algorithm Flaw: False
Findings: 0
```

Findings are listed one per line with their severity. A malformed token prints `error: ...` to stderr and exits with status 2.
The tool does not verify RSA or ECDSA signatures; `JWTAuditor.verify_hmac` verifies HS256, HS384 and HS512 when you have the secret.

The same command works as `python3 -m jwt_audit.cli ...` from the project directory.

## Python API Usage

```python
from jwt_audit.auditor import JWTAuditor

token_info = JWTAuditor.inspect("eyJhbGciOiAibm9uZSIgfQ.eyJzdWIiOiAidGVzdCJ9.")
if token_info.is_none_algorithm:
    print("Security Alert: Token uses 'none' algorithm!")
for finding in token_info.findings:
    print(finding.severity.value, finding.title)
```

## Running Tests

```bash
python3 -W error -m unittest discover tests
```

## License

MIT License. See LICENSE for details.
