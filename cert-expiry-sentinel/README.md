# cert-expiry-sentinel

Zero-dependency SSL and TLS certificate expiration monitor and scanner.

## Overview

Expired TLS certificates cause unexpected production downtime, degraded customer trust, and broken API pipelines. `cert-expiry-sentinel` is a lightweight, pure-standard-library Python utility designed to scan network endpoints, inspect X.509 validity windows, and alert system administrators before certificates expire.

It requires no external dependencies (like pyOpenSSL or cryptography), operating strictly through Python's built-in `ssl` and `socket` modules.

## Features

- Zero Runtime Dependencies: Operates exclusively with Python standard libraries.
- Multi-Endpoint Inspection: Scans domains, IPv4 and IPv6 addresses (`[::1]:8443`), and custom TCP ports one after another.
- Expiration Threshold Warning: Configurable days-remaining alert threshold (e.g., 30, 45, or 60 days), applied to the earliest expiry anywhere in the presented chain.
- Chain Checks: Issuer/subject linkage, validity of every certificate, CA basic constraints, path length limits, and signature verification for RSA PKCS#1 v1.5 (SHA-1/224/256/384/512) and ECDSA P-256/P-384, implemented with the standard library only. For a host, the chain is the one the server sends; Python 3.9 and older cannot read it, and there it is completed from `--cafile`.
- Hostname Coverage: RFC 6125 style matching of SAN DNS and IP entries (single left-most wildcard label, CN only when no DNS SAN exists).
- Expired and Untrusted Certificates Still Reported: When verification fails, the certificate is fetched again without verification so its expiry and chain are still shown, together with the verification error.
- Local Files: Inspect PEM bundles (leaf first) or DER files with `--file`.
- JSON Output: `--json` prints one object per target.
- Automation and CI/CD Friendly: Returns deterministic exit codes (0 when every target is OK, 1 otherwise, 2 for wrong options).
- Diagnostic Error Reporting: Captures handshake timeouts, DNS resolution failures, invalid ports, and untrusted certificate authority errors.
- Hardened DER Parsing: Malformed, truncated or oversized input is rejected with an error row instead of a crash; lengths over 4 octets, high tag numbers, truncated or non-minimal OIDs and malformed times are refused.

## Installation

```bash
git clone https://gitlab.com/jk9576/cert-expiry-sentinel.git
cd cert-expiry-sentinel
pip install -e .
```

## CLI Usage

### Check Multiple Hosts

```bash
cert-sentinel example.com github.com:443 gitlab.com:443
```

Sample output (from a run on 2026-11-21 including a deliberately expired host):

```
Host                           Status     Days Left    Common Name               Expires On
-----------------------------------------------------------------------------------------------
github.com:443                 OK         67d          github.com                2027-01-27 23:59 UTC
expired.badssl.com:443         EXPIRED    -4241d       *.badssl.com              2015-04-12 23:59 UTC
    - verification failed: certificate has expired
    - cert 0 (*.badssl.com) expired on 2015-04-12
    - cert 2 (COMODO RSA Certification Authority) expired on 2020-05-30
```

Statuses, in order of precedence: `ERROR` (no certificate could be read), `EXPIRED` (leaf expired), `INVALID` (verification error, hostname not covered, or a chain issue), `WARN` (leaf or any chain certificate expires within `--warn-days`), `OK`.

### Set Custom Warning Threshold

```bash
cert-sentinel --warn-days 60 api.internal.corp:8443
```

### Inspect Certificate Files

```bash
cert-sentinel --file tests/fixtures/rsa_chain.pem --hostname a.wild.example.test
cert-sentinel --file tests/fixtures/pathlen_chain.pem --file tests/fixtures/expired_chain.pem
```

```
Host                           Status     Days Left    Common Name               Expires On
-----------------------------------------------------------------------------------------------
tests/fixtures/pathlen_chain.pem INVALID    4788d        deep.example.test         2040-01-01 00:00 UTC
    - cert 1 (Sentinel Sub CA) exceeds the issuer's path length limit of 0
tests/fixtures/expired_chain.pem EXPIRED    -539d        old.example.test          2025-06-01 00:00 UTC
    - cert 0 (old.example.test) expired on 2025-06-01
```

### JSON Output

```bash
cert-sentinel --file tests/fixtures/ec_chain.pem --json
```

Each object contains `host`, `port`, `status`, `error`, `common_name`, `organization`, `issuer`, `serial_number`, `signature_algorithm`, `san`, `not_before`, `not_after`, `days_remaining`, `is_expired`, `clock_skew_warning`, `hostname_match`, `verify_error`, `chain_not_after`, `chain_days_remaining`, `chain` (per certificate: `subject`, `issuer`, `not_after`, `days_remaining`, `is_ca`, `signature_algorithm`, `signature_valid`) and `chain_issues`. In an `ERROR` object, `days_remaining` and `is_expired` are `null`. `signature_valid` is `null` when the issuer is not in the presented chain or the algorithm (for example RSA-PSS or Ed25519) is not supported.

### Options

| Option | Meaning |
| :--- | :--- |
| `--warn-days N` | Warning threshold in days (default 30) |
| `--timeout S` | Connection timeout in seconds (default 5) |
| `--file PATH` | Inspect a PEM bundle or DER file; repeatable |
| `--hostname NAME` | With `--file`, check that the certificate covers `NAME` |
| `--cafile PEM` | Trust only the CA certificates in this file (for internal CAs) |
| `--json` | JSON array output |

The same commands work as `python3 -m cert_sentinel.cli ...` from the project directory.

## Python API Usage

```python
from cert_sentinel import CertificateChecker

checker = CertificateChecker(timeout=5.0)
info = checker.check_host("example.com", 443)

if info.error:
    print(f"Could not check {info.hostname}: {info.error}")
elif info.is_expired:
    print(f"Alert: Certificate for {info.hostname} expired {abs(info.days_remaining)} days ago!")
elif info.days_remaining < 30:
    print(f"Warning: {info.hostname} certificate expires in {info.days_remaining} days.")
else:
    print(f"{info.hostname} certificate is valid until {info.not_after.isoformat()}.")

print(info.status(warn_days=30), info.hostname_match, info.chain_issues)
```

Chains can also be checked offline:

```python
from cert_sentinel.checker import load_certificates

with open("tests/fixtures/rsa_chain.pem", "rb") as fh:
    ders = load_certificates(fh.read())
report = checker.parse_der_cert(ders[0], chain=ders)
print([link.signature_valid for link in report.chain])  # [True, True, True]
```

## Running Tests

Execute the unit test suite:

```bash
python3 -W error -m unittest discover tests
```

The handshake tests start a local TLS server with throwaway certificates created by the `openssl` command at test time, and one test compares chain verdicts with `openssl verify`; these are skipped when `openssl` is not installed. The certificates in `tests/fixtures` are public certificates only and can be regenerated with `tests/fixtures/make_fixtures.sh`.

## License

MIT License. See LICENSE for details.
