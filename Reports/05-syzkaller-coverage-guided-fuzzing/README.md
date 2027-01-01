# Coverage-Guided Linux Kernel Fuzzing (`syzkaller`, `KCOV` & `KASAN`)

> **Level:** Master's Year 2 / Kernel Security & Fuzzing Research

## 1. Technical Overview

Kernel fuzzing targets system call entry points (`entry_SYSCALL_64`) by synthesizing and mutating stateful syscall sequences inside isolated VMs:

- **Execution Loop:** `syz-manager` (VM orchestration, corpus & crash DB) → `syz-fuzzer` (mutation + coverage feedback) → `syz-executor` (in-VM syscall execution).
- **Kernel Instrumentation:**
  - **`KCOV`:** Collects per-syscall PC/edge coverage to retain inputs that unlock deeper kernel CFG paths.
  - **`KASAN`:** Shadow-memory instrumentation catching Out-of-Bounds (OOB) reads/writes and Use-After-Free bugs.
- **Reproducer Synthesis (`syz-repro` / `syz-prog2c`):** Minimizes a crashing syscall program, then emits standalone C code.

### Analyzed Vulnerability Pattern: `ext4_xattr_set_entry` Integer Underflow
- **Call Path:** `ksys_fallocate` → `vfs_fallocate` → `ext4_fallocate` → `ext4_convert_inline_data_nolock` → `ext4_xattr_ibody_set` → `ext4_xattr_set_entry`.
- **Root Cause:** Converting inline data on an inode with xattrs and a corrupted ibody metadata state causes an integer underflow, passing size **`-16`** into `memmove()` and triggering a `KASAN: out-of-bounds Read`.
- **Reproducibility Challenge:** Standalone C reproducers frequently fail when a crash depends on multi-threaded race conditions or transient corrupted filesystem image state not captured by the single syscall trace.

```mermaid
flowchart LR
    Mgr["syz-manager (Corpus + Crash DB)"] --> Fuz["syz-fuzzer (Edge Feedback + Mutation)"]
    Fuz --> Exe["syz-executor (QEMU VM)"]
    Exe -->|"Syscall Sequence"| K["Linux Kernel (KCOV + KASAN)"]
    K -->|"New CFG Edges"| Fuz
    K -->|"KASAN Crash Report"| P2C["syz-prog2c (C Reproducer)"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py):
  - `MiniExt4Inode`: Stateful 13-edge model of `create`, `write_inline`, `setxattr`, `corrupt_ibody`, and `fallocate` with a `KASAN` bounds-checked `memmove` that reproduces the exact `-16` underflow.
  - `run_fuzzer(guided=True/False)`: Compares blind random syscall generation against `KCOV`-guided corpus mutation across 10 seeds.
  - `syz_prog2c()`: Emits C code for the discovered crash, as found (not minimized). The corrupted metadata step has no syscall, so it stays a comment and the C code alone does not crash a real kernel.
- [`test_poc.py`](test_poc.py): Verifies exact `-16` `KasanViolation` detection and confirms the coverage-guided fuzzer discovers the crash and generates C output that compiles.

```bash
python3 Reports/05-syzkaller-coverage-guided-fuzzing/poc.py
python3 -W error -m unittest discover -s Reports/05-syzkaller-coverage-guided-fuzzing -v
```

---

## 3. Benchmark Results & Visual Analysis

| Fuzzer Mode | Runs That Crashed (10 seeds, budget=2500) | Mean Executions to First Crash | Ratio |
| :--- | ---: | ---: | :--- |
| Blind Random Syscall Fuzzer | 1 / 10 | ≥ 2,444.0 | 1.00x |
| **Coverage-Guided (`KCOV` + Corpus)** | **7 / 10** | **≥ 1,276.3** | **1.91x fewer** |

A run with no crash inside the budget counts as 2,500 executions, so both means are lower bounds and the ratio is not an exact speedup.

![Executions to First KASAN Crash](charts/fuzz_time_to_crash.svg)

![Edge Coverage Growth Curve](charts/fuzz_coverage_curve.svg)
