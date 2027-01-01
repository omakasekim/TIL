# Proof-Carrying Code (PCC): VCGen, Proof Certificates & Tiny Trusted Checker

> **Level:** PhD Year 5

## 1. Technical Overview

**Proof-Carrying Code (PCC)** shifts the burden of safety verification from the code consumer to the code producer, shrinking the **Trusted Computing Base (TCB)** to a tiny, mechanical proof checker:

- **Untrusted Producer (Compiler + Prover):** Compiles a kernel into register bytecode and synthesizes explicit Hoare-style derivation trees (`AXIOM_PARAM`, `AXIOM_CONST`, `RULE_ADD`, `RULE_MASK`, `RULE_BOUNDS_OK`) proving every `LOAD`/`STORE` index satisfies $0 \le \text{idx} < \text{len}(\text{arr})$.
- **Tiny Trusted Proof Checker (TCB):** Mechanically validates each rule application in linear $O(|\text{code}| + |\text{cert}|)$ time against the bytecode instructions and preconditions, and requires each rule to cite the definition that actually reaches the point of use (a proof about an overwritten register is worthless)—without trusting the compiler, optimizer, or theorem prover.
- **Tamper Resistance:** A change to the bytecode that breaks a derivation (e.g., widening a bitmask past array length, or overwriting a checked index) or to the certificate (forging a tighter interval) is deterministically rejected by the TCB before execution.

```mermaid
flowchart LR
    SRC["Untrusted Producer: Bytecode + Prover"] --> CERT["Explicit Interval Derivation Certificate"]
    SRC --> CODE["Register Bytecode"]
    CERT --> TCB["Tiny Trusted Proof Checker (TCB)"]
    CODE --> TCB
    TCB -->|Valid| EXEC["Zero-Overhead Safe Execution"]
    TCB -->|Invalid/Tampered| REJ["Reject Before Execution"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/verification-proof-carrying-code-certificates/poc.py
python3 -W error -m unittest discover -s Reports/verification-proof-carrying-code-certificates -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Certificate Size & Prover vs. TCB Checker Latency

| Kernel Size (Instrs) | Memory Ops | Certificate Nodes | Estimated Certificate Size (Bytes, 24 per node) | Prover Time (ms) | TCB Checker Time (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `16 ins` | 8 | 32 | 768 | `0.044` | `0.054` |
| `64 ins` | 32 | 128 | 3,072 | `0.206` | `0.132` |
| `128 ins` | 64 | 256 | 6,144 | `0.214` | `0.240` |
| `256 ins` | 128 | 512 | 12,288 | `0.454` | `0.505` |

- **Soundness Checks:** Both forged certificates (`forged_cert_rejected = true`) and post-certification bytecode tampering (`tampered_code_rejected = true`) are rejected by the TCB checker.

![PCC Certificate Size](charts/pcc_certificate_size.svg)

![PCC Prover vs Checker](charts/pcc_prover_vs_checker.svg)
