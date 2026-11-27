# Graduate OS & Virtual Memory: 4-Level Radix Tables, THP & Multi-Gen LRU (MGLRU)

> **Level:** Master's Year 1

## 1. Technical Overview

Graduate operating systems memory management focuses on minimizing address-translation overhead and protecting hot working sets from page-cache pollution:

- **4-Level x86_64 Radix Page Table vs. 2 MiB THP:** Standard 4 KiB pages require 4 memory references per TLB miss (`PML4 → PDPT → PD → PT`) and cover only 256 KiB in a 64-entry dTLB. Promoting to 2 MiB Transparent Huge Pages stops the walk at `PD` (3 levels, -25% walk refs) and expands TLB reach **512x** (to 128 MiB).
- **Multi-Generational LRU (MGLRU) Scan Resistance:** Classic LRU and FIFO evict frequently accessed hot pages when a sequential streaming scan floods the page cache. MGLRU ages pages across generations and isolates single-reference scan pages in older/lower tiers so they are evicted before multi-reference hot pages.

```mermaid
flowchart LR
    VA["48-bit Virtual Address"] --> PML4["PML4 (9b)"] --> PDPT["PDPT (9b)"] --> PD["PD (9b)"]
    PD -->|"2 MiB THP (PS=1)"| Phys2M["2 MiB Physical Frame (512x TLB Reach)"]
    PD -->|"4 KiB Base"| PT["PT (9b)"] --> Phys4K["4 KiB Physical Frame"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Graduate/01-advanced-os-virtual-memory/poc.py
python3 -W error -m unittest discover -s Graduate/01-advanced-os-virtual-memory -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 TLB Reach (64-Entry dTLB, 20,000 Random Accesses)

| Working Set | 4 KiB Hit Rate | 2 MiB THP Hit Rate | 4 KiB Page-Walk Refs | 2 MiB THP Page-Walk Refs |
| :--- | ---: | ---: | ---: | ---: |
| 1 MiB | 24.72% | **100.00%** | 60,224 | **3** |
| 8 MiB | 3.17% | **99.98%** | 77,460 | **12** |
| 32 MiB | 0.67% | **99.92%** | 79,464 | **48** |
| 128 MiB | 0.17% | **99.68%** | 79,868 | **192** |

![THP TLB Reach](charts/thp_tlb_reach.svg)

### 3.2 Page Cache Scan Resistance (60 Hot Pages + Periodic Scans, Capacity = 80)

| Policy | Cache Hit Rate (%) |
| :--- | ---: |
| FIFO | 55.57% |
| Classic LRU | 61.18% |
| **MGLRU (4-Generation)** | **78.78%** |

![MGLRU Scan Resistance](charts/mglru_scan_resistance.svg)
