# Confidential Computing: Intel TDX & AMD SEV-SNP Remote Attestation

> **Level:** PhD Year 5

## 1. Technical Overview

Hardware-based **Confidential Virtual Machines (CVMs)** remove the host OS, hypervisor, and cloud control plane from the **Trusted Computing Base (TCB)** by encrypting guest memory in hardware and binding cryptographic identity to a CPU-rooted **Remote Attestation** chain:

- **Intel TDX (DCAP Quote v4):** Measures initial TD firmware and memory into static `MRTD`, extends runtime boot artifacts (kernel, initrd, workload) into hash-chained `RTMR[0..3]` via $\text{RTMR}' = \text{SHA256}(\text{RTMR} \parallel \text{SHA256}(\text{event}))$, binds a verifier-supplied 64-byte `report_data` nonce/TLS key hash, and signs the quote via the Provisioning Certification Key (PCK) chain (`~4,560 B` wire size).
- **AMD SEV-SNP (Attestation Report):** Captures the launch digest (`MEASUREMENT`), enforces **VM Privilege Level (`VMPL = 0`)** isolation so lower-privilege guest components cannot forge reports, checks `debug_enabled = false`, and validates `reported_tcb` against a verifier-enforced minimum TCB security version number using the chip-unique Versioned Chip Endorsement Key (VCEK) (`1,184 B` wire size).
- **Replay & Rollback Defense:** Both verifiers reject tampered runtime measurements, downgraded TCB SVNs, debug-enabled guest policies, non-zero VMPL reports, and replayed verifier nonces before releasing workload secrets.

```mermaid
flowchart LR
    VER["Remote Verifier (Fresh Nonce + Policy)"] -->|Challenge Nonce| CVM["Confidential VM (TDX / SEV-SNP)"]
    CVM --> HW["CPU Hardware Root of Trust (PCK / VCEK)"]
    HW -->|Signed Quote / Report| VER
    VER --> CHK{"Verify Sig, MRTD/RTMR, TCB SVN, VMPL, Nonce"}
    CHK -->|All Checks Pass| REL["Release Secrets / Establish Attested TLS"]
    CHK -->|Any Violation| DENY["Reject Attestation"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/systems-confidential-computing-tdx-sev-attest/poc.py
python3 -W error -m unittest discover -s Reports/systems-confidential-computing-tdx-sev-attest -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Attestation Latency & Wire Format Comparison

The times are for this Python simulator, which signs with HMAC-SHA256 and measures with SHA-256 (real TDX and SEV-SNP measurements are SHA-384, signed with ECDSA). They show the relative hashing work, not the latency of TDX or SEV-SNP hardware. The wire sizes are constants taken from the real formats.

| Architecture | Quote / Report Gen ($\mu$s) | Verifier Check ($\mu$s) | Wire Payload (Bytes) |
| :--- | ---: | ---: | ---: |
| `Intel TDX (DCAP Quote v4)` | `4.32` | `1.38` | `4,560` |
| `AMD SEV-SNP (Report)` | `1.53` | `1.29` | `1,184` |

### 3.2 Adversarial Tampering & Policy Enforcement Matrix

| Attack Scenario | Accepted | Verifier Rejection Code |
| :--- | :--- | :--- |
| Tampered TDX `RTMR` runtime event | `False` | `MEASUREMENT_MISMATCH` |
| Stale TDX TCB firmware rollback | `False` | `STALE_TCB_ROLLBACK` |
| Untrusted SEV-SNP privilege level (`VMPL > 0`) | `False` | `UNTRUSTED_VMPL` |
| Replayed SEV-SNP verifier nonce | `False` | `NONCE_REPLAY_MISMATCH` |

- **Wire & Latency Profile:** SEV-SNP reports are `3.85x` smaller on the wire (`1,184 B` vs `4,560 B`) because VCEK certificates are cached out-of-band rather than embedded in every quote, while the simulated TDX quote needs extra hashing work (`4.32 us` vs `1.53 us`) to extend `RTMR[0..3]` across boot stages.

![Attestation Generation vs Verification Latency](charts/attestation_latency.svg)

![Attestation Wire Payload Size](charts/attestation_wire_size.svg)
