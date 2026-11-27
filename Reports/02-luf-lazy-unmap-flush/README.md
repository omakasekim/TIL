# LUF (Lazy Unmap Flush): Deferred TLB Shootdowns for Tiered DRAM + CXL Memory

> **Level:** PhD Year 1 / Kernel Memory Systems Research

## 1. Technical Overview

In tiered-memory systems combining local DRAM with CXL Memory Expanders under memory pressure (e.g., concurrent multi-model inference exceeding physical DRAM + CXL capacity), aggressive **Page Reclaim** and **DRAM ↔ CXL Page Migration** trigger massive **TLB Shootdown IPI** storms and subsequent TLB miss cascades.

### Core Mechanism
- **Invariant:** Across real Linux workloads (including Copy-on-Write mappings), **99%–99.9%** of unmapped PTEs are **Read-Only (`RO`)**. As long as the underlying physical frame is not overwritten or reallocated for writing, stale `RO` TLB entries remain coherent.
- **Scope:** Restricted to **Anonymous Pages + File Pages** (transparent kernel-initiated reclaim/migration; explicit `munmap()` and `folio_mkclean()` remain eager).
- **Tracked Kernel Objects:** `struct page` (physical frame), `struct mm_struct` (process address space), `struct address_space` (file page cache).
- **Design Evolution:**
  - *Approach 1 (Keep Read Copies Before Freeing):* Delays returning unmapped pages to `pcp`/`buddy` until flush completes — distorts free-page watermarks (`WMARK_LOW`/`WMARK_MIN`) and induces allocator starvation.
  - *Approach 2 (Keep Read Copies Residing Allocator):* Lets pages flow through vanilla `pcp`/`buddy` while tracking pending shootdown CPU masks; flushes lazily on page reallocation (or skips entirely if incidental context-switch TLB flushes already cleared the CPUs). Requires `want_init_on_free() == false` and `should_skip_kasan_poison() == true`.
- **Write-Mapping Guard:** `handle_mm_fault()` enforces `if (vma->vm_flags & VM_WRITE) luf_flush_mm(mm);` before exposing writable mappings. Debug verification instruments `kmap()` and `{pte,pmd,pud}_mkwrite()`.

```mermaid
flowchart LR
    U["RO Page Unmap (Reclaim / Migration)"] --> A["Return to pcp / buddy (Track pending CPUs)"]
    A -->|"Incidental CPU TLB Flush"| S["Skip IPI Shootdown"]
    A -->|"Reallocation / VM_WRITE Fault"| F["Flush Remaining Pending CPUs"]
    F --> C["Sanity Check: kmap() / *_mkwrite()"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): 16-CPU tiered DRAM+CXL TLB & allocator simulator comparing `vanilla`, `luf_approach1`, and `luf_approach2`, including `handle_mm_fault_write()` and `kmap`/`mkwrite` sanity checking.
- [`test_poc.py`](test_poc.py): Validates IPI reduction, allocator prerequisite enforcement, zero sanity violations, and write-fault flush guarantees.

```bash
python3 Reports/02-luf-lazy-unmap-flush/poc.py
python3 -W error -m unittest discover -s Reports/02-luf-lazy-unmap-flush -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 16-CPU Reclaim/Migration Simulation (3,000 Steps, 99% RO)

| Mode | Total TLB Shootdown IPIs | Shootdown Calls | Skipped Flushes | Allocator Starvations | Sanity Violations |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Vanilla Eager | 1,913 | 1,420 | 0 | 0 | 0 |
| LUF Approach 1 | 248 | 189 | 1,132 | **1,465** | 0 |
| **LUF Approach 2** | **262 (-86.3%)** | **198** | **1,123** | **0** | **0** |

![TLB Shootdown IPI Comparison](charts/luf_ipi_comparison.svg)

![RO Ratio Sensitivity](charts/luf_ro_ratio_sweep.svg)

### 3.2 Reference Hardware-Scale Characteristics (64-Core Xeon + DRAM 42GB + CXL 96GB)
- TLB shootdown interrupts (`grep TLB /proc/interrupts`): **-95%+ reduction**
- `dTLB-load-misses`: ~49% reduction; `dTLB-store-misses`: ~75% reduction; `iTLB-load-misses`: ~83% reduction
- End-to-end inference latency: ~4% reduction, with synchronization granularity on allocation paths representing the primary remaining tuning trade-off.
