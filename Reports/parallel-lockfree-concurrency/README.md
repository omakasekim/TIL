# Parallel & Lock-Free Concurrency: ABA, Epoch Reclamation & MESI False Sharing

> **Level:** Master's Year 2

## 1. Technical Overview

Lock-free data structures avoid mutual-exclusion deadlocks and priority inversion by relying on atomic hardware primitives such as Compare-And-Swap (`CAS`). However, building production-grade lock-free algorithms on modern multicore CPUs requires solving three subtle hardware and memory-reclamation hazards:

1. **The ABA Problem:** If Thread 1 reads head pointer `A` (with `next = B`), gets preempted, and Thread 2 pops `A`, pops `B`, frees `B`, and pushes a new node allocated at the recycled address `A`, Thread 1's untagged `CAS(head, A, B)` falsely succeeds and corrupts `head` to point to freed node `B`. Pairing the pointer with a monotonic version counter (**Tagged CAS**) rejects stale updates.
2. **Epoch-Based Reclamation (EBR):** Lock-free readers cannot safely `free()` unlinked nodes while another thread may still hold a pointer to them. EBR pins active threads to a global epoch and defers reclamation until all active threads have exited epochs older than a node's retirement epoch.
3. **MESI Cache-Line False Sharing:** On 64-byte cache-line CPUs, packing independent per-core 8-byte counters into adjacent addresses forces every write to broadcast a Read-For-Ownership (RFO) invalidation across cores. Aligning each counter to a 64-byte boundary eliminates cross-core coherence traffic.

```mermaid
flowchart LR
    T1["Thread 1: Read head=(A,v0)"] --> Preempt["Preempted"]
    T2["Thread 2: Pop A, Pop B, Push A' -> (A,v3)"] --> CAS["T1 Resumes CAS"]
    Preempt --> CAS
    CAS -->|"Untagged CAS"| Corrupt["ABA Corruption: head -> freed B"]
    CAS -->|"Tagged CAS + EBR"| Safe["CAS Rejected; B Reclaimed After Unpin"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements a deterministic lock-free Treiber stack interleaving comparing untagged CAS against version-tagged CAS + Epoch-Based Reclamation (`AbaStackSim`), alongside a MESI cache-coherence RFO invalidation simulator comparing packed 8-byte counters against 64-byte cache-line padding across 2 to 16 cores.
- [`test_poc.py`](test_poc.py): Verifies that untagged CAS triggers ABA corruption while tagged CAS + EBR prevents both ABA corruption and premature use-after-free, and confirms 64-byte padding reduces MESI RFO invalidations to zero.

```bash
uv run --python 3.12 python -W error Reports/parallel-lockfree-concurrency/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/parallel-lockfree-concurrency -v
```

---

## 3. Benchmark Results & Visual Analysis

### ABA & Epoch-Based Reclamation Safety

| Mechanism | Stale `T1` CAS Succeeded | ABA Corruption Detected | Nodes Freed While `T1` Pinned | Nodes Freed After `T1` Unpin |
| :--- | :--- | :--- | ---: | ---: |
| Untagged CAS | `True` | `True` (Corrupt) | 0 | 1 |
| **Tagged CAS + EBR** | **`False`** | **`False` (Safe)** | **0** | **1** |

### MESI Cache-Line False Sharing (500 Writes / Core)

| Core Count | Unpadded RFO Invalidations | Unpadded Invalidation Rate | 64B Padded RFO Invalidations | 64B Padded M-State Hits |
| :--- | ---: | ---: | ---: | ---: |
| `2 Cores` | 999 | 99.90% | **0** | 998 |
| `4 Cores` | 1,999 | 99.95% | **0** | 1,996 |
| `8 Cores` | 3,999 | 99.98% | **0** | 3,992 |
| `16 Cores` | 7,998 | 99.98% | **0** | 7,984 |

![MESI Cache-Line False Sharing](charts/mesi_false_sharing.svg)

![ABA and EBR Safety](charts/aba_ebr_safety.svg)
