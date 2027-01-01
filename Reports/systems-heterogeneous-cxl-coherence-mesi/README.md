# Heterogeneous CXL.cache / CXL.mem Coherence (MESI + Bias Modes)

> **Level:** PhD Year 2

## 1. Technical Overview

**Compute Express Link (CXL)** Type-2 accelerators share coherent **Host-Managed Device Memory (HDM-DB)** with the Host CPU across PCIe/CXL links, introducing asymmetric latency between local HBM (~45 ns) and cross-link `CXL.cache` host snoops (~165 ns):

- **Strict MESI Invariants:** Enforces Single-Writer Multiple-Reader (SWMR) and Data-Value Coherence across Host and Device caches on every read/write transaction.
- **Host-Bias vs Device-Bias Modes:** In **Host-Bias** mode, every accelerator cache miss must traverse `CXL.cache` to query the Host coherence directory. In **Device-Bias** mode, the accelerator accesses its local HDM directly without host snoops whenever the Host holds no cached copy, cutting latency by >2.4x and eliminating 100% of cross-link snoops on device-local workloads.
- **Bias-Flip Coherence:** Switching bias modes cleanly flushes dirty `M` lines back to HDM and invalidates stale copies so data values are never lost.

```mermaid
flowchart LR
    Dev["CXL Type-2 Accelerator Cache"] -->|"Miss"| Bias{"HDM-DB Bias Mode?"}
    Bias -->|"Host-Bias"| Snoop["CXL.cache Host Directory Snoop (~165 ns)"]
    Bias -->|"Device-Bias (Host=I)"| Local["Direct Local HBM Access (~45 ns, 0 Snoops)"]
    Snoop --> MESI["MESI SWMR + Data-Value Invariant Check"]
    Local --> MESI
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/systems-heterogeneous-cxl-coherence-mesi/poc.py
python3 -W error -m unittest discover -s Reports/systems-heterogeneous-cxl-coherence-mesi -v
```

---

## 3. Benchmark Results & Visual Analysis

Latencies are modeled from fixed costs: cache hit 4 ns, local HBM 45 ns, `CXL.cache` snoop 165 ns.

### 3.1 Host-Bias vs Device-Bias across Accelerator Locality Ratios (800 Coherent Ops)

| Device Access Share | Host-Bias Latency (ns) | Device-Bias Latency (ns) | Host-Bias Snoops | Device-Bias Snoops |
| :--- | ---: | ---: | ---: | ---: |
| 0% | 18.89 | 18.89 | 74 | 74 |
| 25% | 70.81 | 68.42 | 332 | 316 |
| 50% | 86.11 | 81.01 | 408 | 374 |
| 75% | 73.03 | 65.23 | 343 | 291 |
| 100% | 18.89 | **7.79** | 74 | **0** |

![CXL Bias Latency](charts/cxl_bias_latency.svg)

![CXL Snoop Traffic](charts/cxl_snoop_traffic.svg)
