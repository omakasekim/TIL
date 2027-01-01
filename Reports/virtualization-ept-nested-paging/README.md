# Hardware Virtualization: EPT 2D Nested Paging, PWC & Huge Pages

> **Level:** Master's Year 2

## 1. Technical Overview

Under hardware-assisted virtualization (Intel VT-x EPT / AMD NPT), translating a Guest Virtual Address (`gVA`) to a Host Physical Address (`hPA`) on a TLB miss requires a **two-dimensional page walk**. On x86-64 with 4-level guest page tables and 4-level Extended Page Tables (EPT), every guest page-table level lookup itself requires a full 4-level EPT translation, plus one final EPT walk for the leaf guest physical address:

$$(L_g + 1)(L_h + 1) - 1 = (4 + 1)(4 + 1) - 1 = 24 \text{ memory accesses per TLB miss.}$$

Modern CPUs mitigate this 2D page-walk amplification through three hardware mechanisms:
1. **EPT Page-Walk Cache (PWC):** Caches upper EPT translation levels (PML4, PDPT, PD) so repeated host translations during a guest walk skip upper levels.
2. **2 MiB Huge Pages:** Collapses both guest and EPT walks from 4 levels to 3 levels ($(3+1)(3+1)-1 = 15$ cold accesses) while expanding TLB reach by **512×**.
3. **VPID-Tagged TLBs:** Tag TLB entries with a Virtual Processor ID so VM-exits and VM-entries avoid flushing cached `gVA -> hPA` translations.

```mermaid
flowchart LR
    GVA["Guest Virtual Address (gVA)"] --> TLB{"VPID-Tagged TLB"}
    TLB -->|"Hit (0 mem reads)"| HPA["Host Physical Address (hPA)"]
    TLB -->|"Miss"| GWalk["Guest PT Walk (L4 -> L1)"]
    GWalk -->|"Each Guest PTE gPA"| PWC{"EPT Page-Walk Cache"}
    PWC -->|"Hit"| EPTLeaf["1 EPT Leaf Read"]
    PWC -->|"Miss"| EPTFull["Full EPT Walk (L4 -> L1)"]
    EPTLeaf --> HPA
    EPTFull --> HPA
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements a 2D nested MMU simulator (`NestedMMUSimulator`) with VPID-tagged LRU TLB, EPT Page-Walk Cache (PWC), and 2 MiB huge-page support. Benchmarks worst-case cold misses and 4,000-access 80/20 locality traces across working sets from 32 to 8,192 pages.
- [`test_poc.py`](test_poc.py): Verifies exact worst-case 24-access 4×4 walks, 15-access 3×3 huge-page walks, and strict memory-access reduction from PWC and 2 MiB huge pages under large working sets.

```bash
uv run --python 3.12 python -W error Reports/virtualization-ept-nested-paging/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/virtualization-ept-nested-paging -v
```

---

## 3. Benchmark Results & Visual Analysis

### Single TLB Miss Cost (`gVA -> gPA -> hPA`)

Rows with a page-walk cache are measured after one walk of a neighbouring page has filled it:

| Hardware Configuration | Memory Accesses / TLB Miss | Reduction vs. Naive 2D |
| :--- | ---: | ---: |
| Naive 2D Nested Walk (4 KiB) | 24 | 1.00× |
| EPT + Page-Walk Cache (4 KiB) | 9 | **2.67×** |
| 2 MiB Huge Pages (3×3 Walk) | 15 | **1.60×** |
| **EPT + PWC + 2 MiB Huge Pages** | **7** | **3.43×** |

### Working Set Scaling (4,000 Lookups, 64-Entry TLB, 80/20 Locality)

| Working Set (4 KiB Pages) | Naive 2D Avg Accesses | EPT+PWC Avg Accesses | PWC + 2 MiB Huge Avg Accesses | Naive TLB Hit % | Huge TLB Hit % |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `32 pages` | 0.19 | 0.07 | **0.00** | 99.20% | 99.98% |
| `128 pages` | 2.81 | 1.05 | **0.00** | 88.30% | 99.98% |
| `512 pages` | 14.13 | 5.30 | **0.00** | 41.12% | 99.98% |
| `2048 pages` | 21.41 | 8.03 | **0.01** | 10.78% | 99.90% |
| `8192 pages` | 23.34 | 8.76 | **0.03** | 2.75% | 99.60% |

![2D Nested Page-Walk Cost per TLB Miss](charts/nested_walk_accesses.svg)

![Working Set Page-Walk Latency](charts/working_set_walk_latency.svg)
