# Hardware Speculative Execution: Spectre v1 Bounds-Check Bypass & Mitigations

> **Level:** PhD Year 3

## 1. Technical Overview

Spectre v1 (CVE-2017-5753) exploits out-of-order speculative execution across conditional bounds checks (`if (idx < array1_size)`) to leak out-of-bounds memory through microarchitectural cache side channels:

- **Branch Predictor Mistraining & Transient Window:** Repeated valid in-bounds accesses saturate the CPU's 2-bit Branch History Table (BHT) to *Strongly Taken*. When an attacker supplies an out-of-bounds `idx`, the CPU speculatively executes `probe_array[array1[idx] * 64]` before the bounds check resolves.
- **Architectural Squash vs. Persistent Cache State:** On misprediction, the Reorder Buffer (ROB) rolls back all architectural registers (returning `0`), but the L1 data cache line touched by `secret_byte * 64` remains hot. A **Flush+Reload** timing sweep distinguishes the cache hit (`~5.1 cycles`) from DRAM misses (`~181.5 cycles`), recovering the secret byte.
- **Mitigations:** `LFENCE` serializes execution (0% leakage, `22.0` cycles/access), whereas branchless index masking (`array_index_nospec`: `idx &= mask`) prevents OOB speculative dataflow at only `6.0` cycles/access (**3.67x** faster than `LFENCE`).

```mermaid
flowchart LR
    TR["Train 2-Bit BHT (In-Bounds Calls)"] --> OOB["Issue Malicious OOB idx"]
    OOB --> SPEC["Speculative Load: probe[secret * 64]"]
    SPEC --> SQ["ROB Squash (Registers Rolled Back)"]
    SQ --> FR["Flush+Reload Timing Sweep (Hit 5c vs Miss 181c)"]
    FR --> LEAK["100% Secret Byte Recovery"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/systems-hardware-speculative-spectre-bounds/poc.py
python3 -W error -m unittest discover -s Reports/systems-hardware-speculative-spectre-bounds -v
```

---

## 3. Benchmark Results & Visual Analysis

All cycle counts come from the simulator in `poc.py`, which uses fixed costs (L1 hit 4, DRAM miss 180, LFENCE +18, masking +2, with jitter on probes). Nothing here was timed on a CPU.

### 3.1 Spectre v1 Attack Recovery & Benign Access Latency (`SECRET_KEY_2026!`, 16 Bytes)

| Mitigation Mode | Bytes Leaked | Leak Rate (%) | Avg Benign Cycles | Secret Line Probe Latency |
| :--- | ---: | ---: | ---: | ---: |
| `Unmitigated` | 16 / 16 | **`100.0%`** | `4.0` | `5.1 cycles` (L1 Hit) |
| `LFENCE Barrier` | 0 / 16 | **`0.0%`** | `22.0` | `181.5 cycles` (DRAM Miss) |
| `Index Masking (nospec)` | 0 / 16 | **`0.0%`** | **`6.0`** | `181.4 cycles` (DRAM Miss) |

![Spectre Leak Rate](charts/spectre_leak_rate.svg)

![Spectre Mitigation Cycles](charts/spectre_mitigation_cycles.svg)
