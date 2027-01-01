# Security: Trusted Execution Environments (SGX Enclave Isolation & Attestation)

> **Level:** Master's Year 2

## 1. Technical Overview

Hardware **Trusted Execution Environments (TEEs)** such as Intel SGX remove the host operating system, hypervisor, and cloud administrator from the Trusted Computing Base (TCB). Sensitive code and data execute inside an encrypted **Enclave Page Cache (EPC)** guarded by the CPU's Memory Encryption Engine (MEE):

1. **EPC Hardware Isolation:** Any direct read or write by untrusted ring-0 OS or hypervisor code to EPC pages is blocked by hardware access controls.
2. **Cryptographic Measurement (`MRENCLAVE`) & Remote Attestation:** During enclave creation (`ECREATE`/`EADD`/`EEXTEND`), the CPU extends a SHA-256 hash chain over every code and initial data page into `MRENCLAVE`. To prove its identity to a remote relying party, the hardware signs an attestation quote (`HMAC-SHA256` over `MRENCLAVE || report_data || nonce`) using a CPU-fused attestation key; the verifier checks signature, expected `MRENCLAVE`, and nonce freshness to defeat binary tampering, forgery, and replay attacks.
3. **EPC Paging Cliff:** When an enclave's working set exceeds the physical EPC size (e.g., 128 MiB in SGX v1), pages must be encrypted and evicted to untrusted DRAM (`EWB`) and later decrypted/integrity-checked on reload (`ELDU`), causing a dramatic latency cliff.

```mermaid
flowchart LR
    Code["Enclave Pages"] -->|"EEXTEND SHA-256"| MR["MRENCLAVE Digest"]
    MR -->|"HW Attestation Key + Nonce"| Quote["Signed Attestation Quote"]
    Quote --> Verifier{"Remote Verifier"}
    Verifier -->|"Valid Sig + MR + Fresh Nonce"| Pass["Provision Secrets"]
    Verifier -->|"Tampered / Forged / Replayed"| Reject["Reject Enclave"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements `SGXHardware` (EPC isolation blocking untrusted OS reads, `MRENCLAVE` measurement, and signed quotes), `RemoteVerifier` (nonce replay protection, signature & measurement checks), and an LRU EPC paging simulator across working sets from 32 MiB to 384 MiB on a 128 MiB EPC.
- [`test_poc.py`](test_poc.py): Verifies untrusted OS EPC access faults, remote attestation acceptance/rejection across valid, replayed, and tampered quotes, and the `> 5×` EPC paging cliff above 128 MiB.

```bash
uv run --python 3.12 python -W error Reports/security-tee-sgx-attestation-enclave/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/security-tee-sgx-attestation-enclave -v
```

---

## 3. Benchmark Results & Visual Analysis

### Remote Attestation Security Verification

| Scenario | Verifier Decision | Outcome Code |
| :--- | :--- | :--- |
| Untampered Enclave + Fresh Nonce | **ACCEPT** | `ATTESTATION_VERIFIED` |
| Replayed Valid Quote | **REJECT** | `REPLAY_NONCE_REJECTED` |
| Forged Hardware Signature | **REJECT** | `INVALID_SIGNATURE_REJECTED` |
| Tampered Enclave Code | **REJECT** | `TAMPERED_MRENCLAVE_REJECTED` |

### EPC Paging Slowdown (128 MiB Hardware EPC, 4,000 Accesses)

| Enclave Working Set | EPC Evict/Reload Swaps | Avg Access Latency ($\mu$s) | Slowdown vs. In-EPC (`0.08 us`) |
| :--- | ---: | ---: | ---: |
| `32 MiB` | 0 (fits in EPC) | 0.080 | 1.00× |
| `64 MiB` | 0 (fits in EPC) | 0.080 | 1.00× |
| `128 MiB` | 0 (fits in EPC) | 0.080 | 1.00× |
| `192 MiB` | 1,328 | 14.993 | **187.42×** |
| `256 MiB` | 1,999 | 22.529 | **281.61×** |
| `384 MiB` | 2,684 | 30.221 | **377.77×** |

Latencies are modeled: `0.08 us` for a hit and `45 us` for one `EWB` + `ELDU` swap. Accesses are uniform over an enclave that is already loaded, so the swap rate settles at `1 - 128 / working set`.

![SGX EPC Paging Overhead](charts/sgx_epc_paging_overhead.svg)

![SGX Remote Attestation Security](charts/sgx_attestation_security.svg)
