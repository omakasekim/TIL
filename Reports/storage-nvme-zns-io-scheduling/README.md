# Storage Systems: NVMe Zoned Namespaces (ZNS) vs. Conventional FTL SSD

> **Level:** Master's Year 2

## 1. Technical Overview

Conventional NVMe SSDs expose a random-write block interface over NAND flash—which can only be programmed in pages and erased in large multi-megabyte erase blocks—by running a complex **Flash Translation Layer (FTL)** inside the drive controller. Under random overwrites, valid and stale pages become interleaved inside erase blocks, forcing the FTL's **Greedy Garbage Collector (GC)** to read and rewrite surviving valid pages before erasing a victim block. As drive utilization rises, this drives up the **Write Amplification Factor (WAF)** and injects severe millisecond-scale **p99 write tail-latency stalls**.

**NVMe Zoned Namespaces (ZNS)** eliminate device-side GC by partitioning the namespace into sequential-write-only zones with an explicit write pointer (`wp`):
1. **Sequential `Zone Append`:** Hosts write sequentially to the zone's write pointer; out-of-order writes are rejected.
2. **Host-Managed Placement:** Log-structured filesystems and LSM-tree storage engines (e.g., RocksDB) align SSTable lifetimes to zones so an entire zone expires together.
3. **Explicit `Zone Reset`:** Reclaiming a zone requires a single NVMe reset command with zero valid-page migration, maintaining $\text{WAF} = 1.00$ and flat tail latency, as long as the zone holds no live data. If lifetimes do not match zones, the host must move the live pages first.

```mermaid
flowchart LR
    App["Random Overwrite Workload"] --> FTL["Conventional FTL (LBA->PPA Map)"]
    FTL --> GC["Greedy GC: Copy Valid Pages + Erase Block"]
    GC --> HighWAF["WAF 1.2x -> 4.6x & p99 > 3 ms"]
    Seq["Zone-Aligned Lifetimes (LSM / Log)"] --> Host["Log-Structured Host Placement"]
    App --> Clean["Host-Side Zone Cleaning"]
    Clean --> ZNS
    Host --> ZNS["NVMe ZNS (Zone Append + Zone Reset)"]
    ZNS --> FlatWAF["Device WAF = 1.00x & Constant 45 us p99"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements both a page-mapped `ConventionalFTLSSD` with greedy garbage collection and NAND erase/migration latency modeling, a `ZNSDrive` enforcing sequential `zone_append` and explicit `zone_reset`, and a `HostLogOnZNS` store that replays the FTL's random overwrites on ZNS with host-side zone cleaning. Benchmarks 4,000 updates across 50%–90% utilization on a 40-block (32 pages/block) SSD.
- [`test_poc.py`](test_poc.py): Verifies sequential-append enforcement and zone resets on `ZNSDrive`, and confirms that FTL WAF and p99 latency climb sharply with utilization while ZNS stays at `1.00x` WAF and flat latency for zone-aligned data. Also checks that host cleaning loses no live page.

```bash
uv run --python 3.12 python -W error Reports/storage-nvme-zns-io-scheduling/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/storage-nvme-zns-io-scheduling -v
```

---

## 3. Benchmark Results & Visual Analysis

| Drive Utilization | Conventional FTL WAF | ZNS WAF (Zone-Aligned Lifetimes) | ZNS WAF (Same Random Overwrites, Host Cleaning) | FTL p99 Latency ($\mu$s) | ZNS Append p99 ($\mu$s) | FTL Block Erases |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `50%` | 1.20× | **1.00×** | 1.25× | 1,965.0 | **45.0** | 130 |
| `65%` | 1.56× | **1.00×** | 1.71× | 2,325.0 | **45.0** | 181 |
| `75%` | 2.05× | **1.00×** | 2.38× | 2,625.0 | **45.0** | 246 |
| `85%` | 3.18× | **1.00×** | 4.30× | 2,925.0 | **45.0** | 392 |
| `90%` | 4.59× | **1.00×** | 7.73× | 3,105.0 | **45.0** | 570 |

Latencies are modeled from fixed NAND costs (45 us program, 60 us page migration, 1.5 ms erase). At 90% capacity, conventional FTL garbage collection amplifies physical NAND writes by **4.59×** and inflates p99 write latency by **69×** (`3,105 us` vs. `45 us`).

The `1.00×` column is a sequential log whose zones have expired in full before they are reset. ZNS removes device-side GC, not the need to clean: the same random overwrites cost the host at least as many copies as the FTL made (here more, because it keeps two zones in reserve). The gain comes from placing data with the same lifetime in the same zone.

![Write Amplification Factor: FTL vs ZNS](charts/zns_vs_ftl_waf.svg)

![p99 Write Tail Latency: FTL vs ZNS](charts/zns_tail_latency.svg)
