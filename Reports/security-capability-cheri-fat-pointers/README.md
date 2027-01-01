# Security: CHERI Capability Hardware & 128-Bit Fat Pointers

> **Level:** Master's Year 2

## 1. Technical Overview

Over 70% of high-severity vulnerabilities in C/C++ systems software stem from spatial memory corruption (buffer overflows, sub-object overwrites, forged pointers). **CHERI** (Capability Hardware Enhanced RISC Instructions) enforces fine-grained spatial memory safety and pointer provenance directly in CPU hardware by replacing raw 64-bit integer pointers with **128-bit Architectural Capabilities**:

1. **Inline Bounds & Permissions:** Every capability carries `(address, base, length, perms)` compressed into 128 bits, checked in parallel with every hardware load/store.
2. **1-Bit Hardware Validity Tag:** Tagged DRAM maintains an out-of-band `tag` bit per 128-bit aligned word. Any arbitrary integer cast or byte-wise corruption immediately clears `tag = 0`, preventing pointer forgery.
3. **Strict Monotonicity:** Deriving a sub-capability (`derive`) can only shrink `[base, base + length)` and drop permissions—never widen bounds or escalate privileges.

```mermaid
flowchart LR
    Cap["128-bit Capability (addr, base, len, perms, tag)"] --> Tag{"tag == 1?"}
    Tag -->|"No (Forged)"| Trap["Hardware CHERITrap"]
    Tag -->|"Yes"| Bounds{"base <= addr && addr+w <= base+len?"}
    Bounds -->|"No (Overflow)"| Trap
    Bounds -->|"Yes"| Perm{"req_perm in perms?"}
    Perm -->|"No"| Trap
    Perm -->|"Yes"| Mem["Execute Load / Store"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements immutable `Capability` values with strict monotonic `derive()`, `forge_from_int()`, and `CHERIMemory` enforcing hardware tag, bounds, and permission checks. Runs 5 classic memory-corruption exploits against a flat raw-pointer memory (`RawMemory`) and against CHERI, and models DRAM footprint overhead across 10%–80% pointer densities.
- [`test_poc.py`](test_poc.py): Verifies valid in-bounds load/store execution and confirms CHERI traps all 5 exploit classes (`Heap Overflow`, `Sub-Object Overflow`, `Forged Pointer`, `RO Data Write`, `Bounds Widening`).

```bash
uv run --python 3.12 python -W error Reports/security-capability-cheri-fat-pointers/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/security-capability-cheri-fat-pointers -v
```

---

## 3. Benchmark Results & Visual Analysis

### Exploit Mitigation Suite (5 Memory-Corruption Classes)

| Attack Class | Unsafe 64-bit Raw Pointers | CHERI 128-bit Capabilities | Hardware Trap Reason |
| :--- | :--- | :--- | :--- |
| Heap Buffer Overflow | Vulnerable (0) | **Blocked (1)** | Bounds Violation |
| Sub-Object Struct Overflow | Vulnerable (0) | **Blocked (1)** | Sub-Object Bounds Violation |
| Forged Pointer Dereference | Vulnerable (0) | **Blocked (1)** | Tag Violation (`tag=False`) |
| Write to Read-Only Data | Vulnerable (0) | **Blocked (1)** | Permission Violation |
| Bounds-Widening Escalation | Vulnerable (0) | **Blocked (1)** | Monotonicity Violation |

### DRAM Footprint Overhead vs. Pointer Density (Includes Tag RAM: 1/128 of the Enlarged Heap)

| Workload Pointer Density | `10%` | `25%` | `40%` | `60%` | `80%` |
| :--- | ---: | ---: | ---: | ---: | ---: |
| **Total Heap Memory Overhead** | +10.86% | +25.98% | +41.09% | +61.25% | +81.41% |

![CHERI Exploit Mitigation](charts/cheri_exploit_mitigation.svg)

![CHERI Memory Overhead](charts/cheri_memory_overhead.svg)
