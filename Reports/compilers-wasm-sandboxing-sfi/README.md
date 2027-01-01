# Compilers: WebAssembly Linear Memory Sandboxing & Software Fault Isolation (SFI)

> **Level:** Master's Year 2

## 1. Technical Overview

WebAssembly (Wasm) executes untrusted native-speed code in the same process address space as the host runtime by isolating all guest memory inside a contiguous **Linear Memory** and enforcing **Software Fault Isolation (SFI)**. Production runtimes (Wasmtime, V8, WAVM) choose among three SFI lowering strategies depending on target architecture and address-space width:

1. **Explicit Bounds-Check SFI:** Emits a compare-and-branch (`CMP + JAE trap`, +2 dynamic instructions) before every load/store to verify `base + offset + width <= mem_size`. Works on 32-bit platforms with minimal virtual memory reservation.
2. **Bitmasking SFI:** Restricts linear memory to a power-of-two size $2^k$ and emits a single branchless `AND` (`eff & (2^k - 1)`, +1 instruction), with a few spare bytes after the heap for an access that starts at its last byte, wrapping invalid pointers inside the sandbox without branch mispredictions.
3. **Virtual Memory Guard-Page SFI:** Reserves a 4 GiB+ virtual address range followed by unmapped guard pages (`PROT_NONE`) on 64-bit CPUs. Because 32-bit guest indices plus bounded constant offsets can never jump past the guard region, the JIT emits **0 explicit bounds-check instructions** and relies on the hardware MMU (`SIGSEGV`) to trap out-of-bounds accesses.

```mermaid
flowchart LR
    Load["Wasm LOAD32 / STORE32 (base, offset)"] --> Mode{"SFI Strategy"}
    Mode -->|"Bounds Check (+2 insns)"| BC["CMP + JAE -> SandboxTrap"]
    Mode -->|"Bitmask (+1 insn)"| BM["AND mask -> Confined Inside Heap"]
    Mode -->|"Guard Page (+0 insns)"| GP["Direct Access -> Hardware MMU Trap"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements a stack-based Wasm bytecode VM (`WasmSFIVM`) with a 64 KiB linear memory supporting all three SFI modes, benchmarks dynamic instruction overhead across 10%–80% memory-op workloads, and verifies 100% containment against 100 adversarial out-of-bounds memory probes.
- [`test_poc.py`](test_poc.py): Verifies identical functional load/store roundtrips across all 3 modes, out-of-bounds trap enforcement in bounds-check and guard-page modes, and strict overhead ordering (`guard_page < bitmask < bounds_check`).

```bash
uv run --python 3.12 python -W error Reports/compilers-wasm-sandboxing-sfi/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/compilers-wasm-sandboxing-sfi -v
```

---

## 3. Benchmark Results & Visual Analysis

| Workload Memory-Op Ratio | Bounds-Check SFI Overhead | Bitmasking SFI Overhead | Guard-Page MMU Overhead | Adversarial OOB Probes Contained |
| :--- | ---: | ---: | ---: | ---: |
| `10% mem ops` | +10.20% | +5.10% | **+0.00%** | 100 / 100 |
| `25% mem ops` | +20.75% | +10.38% | **+0.00%** | 100 / 100 |
| `40% mem ops` | +32.33% | +16.17% | **+0.00%** | 100 / 100 |
| `60% mem ops` | +43.74% | +21.87% | **+0.00%** | 100 / 100 |
| `80% mem ops` | +56.83% | +28.41% | **+0.00%** | 100 / 100 |

All three strategies isolate **100/100** out-of-bounds memory probes, while Guard-Page MMU SFI eliminates up to **56.83%** dynamic instruction overhead on memory-intensive kernels.

![SFI Dynamic Instruction Overhead](charts/sfi_instruction_overhead.svg)

![Adversarial Probe Containment](charts/wasm_sandbox_containment.svg)
