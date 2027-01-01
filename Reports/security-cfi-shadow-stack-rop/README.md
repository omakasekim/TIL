# Control-Flow Integrity (CFI), Shadow Stack & ROP Defense

> **Level:** Master's Year 1

## 1. Technical Overview

Memory corruption exploits hijack program control flow via **forward edges** (corrupted function pointers / vtables) or **backward edges** (overwritten stack return addresses for Return-Oriented Programming, ROP):

- **Coarse-Grained CFI:** Restricts indirect calls to any valid function entry and returns to any call-preceded address. Blocks arbitrary mid-instruction ROP gadgets, but misses type-confusion calls and call-preceded cross-function return hijacks.
- **Fine-Grained Forward CFI:** Enforces type-signature equivalence classes at indirect call sites, preventing function-pointer type confusion (e.g., invoking `void(char*, int)` through an `int(char*)` pointer).
- **Hardware Shadow Stack (Intel CET / ARM GCS):** Maintains a hardware-isolated copy of return addresses pushed by `call` and verified on `ret`. Combined with Fine-Grained Forward CFI, it blocks **100% of the 20 ROP and JOP payloads** below (a pointer swapped for another function of the *same* signature would still pass) while lowering return-check cycle overhead on call-heavy workloads.

```mermaid
flowchart LR
    Call["Indirect Call / RET"] --> Fwd{"Fine-Grained Forward CFI"}
    Fwd -->|"Target in Type-Signature Set"| OK1["Allow Indirect Call"]
    Fwd -->|"Mismatch"| Trap["Hardware Fault / Abort"]
    Call --> Bwd{"Hardware Shadow Stack"}
    Bwd -->|"ret_addr == shadow_stack.pop()"| OK2["Allow Return"]
    Bwd -->|"ROP Overwrite Detected"| Trap
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/security-cfi-shadow-stack-rop/poc.py
python3 -W error -m unittest discover -s Reports/security-cfi-shadow-stack-rop -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Attack Mitigation Rate (20-Payload ROP + JOP Suite)

| Defense Policy | Attacks Blocked (%) |
| :--- | ---: |
| Unprotected | 0.0% |
| Coarse-Grained CFI | 50.0% |
| Fine-Grained Forward CFI | 75.0% |
| **Fine CFI + Hardware Shadow Stack** | **100.0%** |

![CFI Attack Mitigation](charts/cfi_attack_mitigation.svg)

### 3.2 Modeled Runtime Cycle Overhead Across Workloads

| Defense Policy | Leaf Compute | Virtual Dispatch | Deep Recursion |
| :--- | ---: | ---: | ---: |
| Coarse CFI | 0.80% | 6.60% | 7.90% |
| Fine Forward CFI | 1.00% | 9.00% | 8.30% |
| **Fine CFI + Shadow Stack (CET)** | **0.70%** | **6.90%** | **4.55%** |

![CFI Overhead](charts/cfi_overhead.svg)
