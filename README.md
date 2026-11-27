# TIL — Computer Science & Systems Engineering Knowledge Base

[![Top Langs](https://github-stats-extended.vercel.app/api?username=Omakasekim)](https://github.com/stats-organization/github-stats-extended)
![](https://tokei.rs/b1/github/omakasekim/TIL)

A structured engineering archive progressing from **undergraduate CS foundations** through **Master's-level systems, compilers, security, and storage internals**, up to **Linux kernel research reports with runnable Proof-of-Concept (PoC) benchmarks and SVG visualizations**.

Every module in [`Reports/`](Reports/) and [`Graduate/`](Graduate/) is zero-dependency Python 3 stdlib, produces deterministic SVG charts, and is verified under `python3 -W error` via [`scripts/verify_all.py`](scripts/verify_all.py).

```bash
# Run all 10 Reports/ and Graduate/ PoCs, regenerate all 22 SVG charts, and execute all -W error tests
python3 scripts/verify_all.py
```

---

## 1. Systems & Kernel Technical Reports (`Reports/`)

Standalone technical analyses paired with runnable PoCs, microbenchmarks, architecture diagrams, and generated SVG charts.

| Report | Technical Focus | Key Measured Result | PoC & Report |
| :--- | :--- | :--- | :--- |
| **01. Linux `v6.17–v7.2` Mitigations & Proxy Execution** | Attack-vector `mitigations` grouping (5 vectors) & Priority Inversion mitigation via CPU context donation | Baremetal syscall overhead `26.9% -> 11.8%`; High-prio response `217 -> 17 ticks` | [`Reports/01-kernel-mitigations-proxy-exec/`](Reports/01-kernel-mitigations-proxy-exec/README.md) |
| **02. LUF (Lazy Unmap Flush)** | Deferred TLB shootdowns for `RO` pages in Tiered DRAM + CXL memory (`pcp`/`buddy` tracking, `VM_WRITE` guard) | **-86.3% TLB shootdown IPIs** (`0` allocator starvations, `0` sanity violations) | [`Reports/02-luf-lazy-unmap-flush/`](Reports/02-luf-lazy-unmap-flush/README.md) |
| **03. GlusterFS in the Kernel (`glfs.ko`)** | Zero-server-change FUSE-to-kernel client port (`gf_dm_hashfn` DHT/`linkto`, AFR `FINODELK`, EC 4+2 GF(256), ONC-RPC/XDR wire pitfalls) | **1.73x** faster local client path; AFR divergence `100/100 -> 0/100` | [`Reports/03-glusterfs-kernel-glfs/`](Reports/03-glusterfs-kernel-glfs/README.md) |
| **04. eBPF Systems Architecture** | Structured Verifier diagnostics, live-patching vs. Killswitch, `netkit` vs. `veth`, `BPF Tokens`, `bpf_arena` zero-copy | Live-patch `100%` benign availability; `netkit` **3.8x** pipeline rate; `bpf_arena` **116.7x** faster | [`Reports/04-ebpf-2026-runtime-verifier-netkit/`](Reports/04-ebpf-2026-runtime-verifier-netkit/README.md) |
| **05. Coverage-Guided Kernel Fuzzing (`syzkaller`)** | `KCOV` edge feedback + `KASAN` bounds detector targeting `ext4_xattr_set_entry` `-16` integer underflow + `syz-prog2c` | **1.91x** faster mean executions-to-crash + automated C reproducer | [`Reports/05-syzkaller-coverage-guided-fuzzing/`](Reports/05-syzkaller-coverage-guided-fuzzing/README.md) |

---

## 2. Master's-Level CS & Systems Curriculum (`Graduate/`)

Graduate-level implementations bridging undergraduate coursework to systems research, each with runnable PoCs, empirical benchmarks, SVG charts, and `-W error` tests.

| Module | Core Topics | Key Measured Result | PoC & Report |
| :--- | :--- | :--- | :--- |
| **01. Advanced OS & Virtual Memory** | 4-level x86_64 radix page walk, 2 MiB THP TLB reach, Multi-Generational LRU (MGLRU) scan resistance | 128 MiB TLB hit rate `0.17% -> 99.68%`; MGLRU `78.78%` vs. LRU `61.18%` | [`Graduate/01-advanced-os-virtual-memory/`](Graduate/01-advanced-os-virtual-memory/README.md) |
| **02. Distributed Systems & Consensus** | Raft leader election & partition fencing, Vector Clocks, Consistent Hashing with Virtual Nodes | Scale-out remapping `88.94% -> 12.08%`; load skew `65.56% -> 11.38%` | [`Graduate/02-distributed-systems-consensus/`](Graduate/02-distributed-systems-consensus/README.md) |
| **03. Compilers & Static Analysis** | Dominators, Dominance Frontiers, minimal SSA `Phi` placement, Interval Abstract Interpretation, Constant Folding + DCE | Static `-16` underflow detection; **67.33%** IR instruction reduction | [`Graduate/03-compilers-static-analysis/`](Graduate/03-compilers-static-analysis/README.md) |
| **04. Systems Security & Cryptography** | `dudect` Welch's t-test timing side-channel detector, domain-separated Merkle proofs, Shamir `(k, n)` over `GF(2^61-1)` | Variable-time `\|t\|=735.07` vs. Constant-time `\|t\|=1.02`; 4096-leaf proof `384 B` | [`Graduate/04-systems-security-cryptography/`](Graduate/04-systems-security-cryptography/README.md) |
| **05. Database & Storage Internals** | LSM-Tree (`MemTable`/SSTable/Bloom/Compaction) RUM trade-offs, MVCC Snapshot Isolation vs. SSI Write-Skew prevention | Bloom filters cut negative disk probes by **98.75%**; SSI aborts Write-Skew | [`Graduate/05-database-storage-internals/`](Graduate/05-database-storage-internals/README.md) |

---

## 3. Systems, Security & Engineering CLI Tools

| Project | Description | Test Command |
| :--- | :--- | :--- |
| **`api-mock-server`** | Dynamic mock API server with token bucket rate limiting and schema routing | `cd api-mock-server && python3 -W error -m unittest discover tests` |
| **`bloom-filter-cli`** | Persistent counting Bloom filter with SHA-256 double hashing, merging, and checksummed binary format (`v0.2.0`) | `cd bloom-filter-cli && python3 -W error -m unittest discover tests` |
| **`cert-expiry-sentinel`** | TLS certificate expiry monitor with pure-Python DER parser and RSA/ECDSA chain verification (`v0.2.0`) | `cd cert-expiry-sentinel && python3 -W error -m unittest discover tests` |
| **`cron-syntax-explainer`** | Cron expression explainer and next-run predictor with special strings and strict validation (`v0.2.0`) | `cd cron-syntax-explainer && python3 -W error -m unittest discover tests` |
| **`csv-sql-query`** | In-memory CSV SQL executor with vectorized type inference and cost planner | `cd csv-sql-query && python3 -W error -m unittest discover tests` |
| **`dns-propagation-tracker`** | Global DNS propagation checker querying multiple public resolvers concurrently | `cd dns-propagation-tracker && python3 -W error -m unittest discover tests` |
| **`entropy-leak-detector`** | Shannon entropy analyzer detecting cryptographic secrets in source code | `cd entropy-leak-detector && python3 -W error -m unittest discover tests` |
| **`env-drift-checker`** | Configuration drift detector comparing environment variables and schemas | `cd env-drift-checker && python3 -W error -m unittest discover tests` |
| **`git-squash-helper`** | Interactive Git commit squasher with rebase conflict analysis | `cd git-squash-helper && python3 -W error -m unittest discover tests` |
| **`ip-cidr-trie`** | High-performance IPv4/IPv6 longest-prefix-match radix tree | `cd ip-cidr-trie && python3 -W error -m unittest discover tests` |
| **`json-schema-infer`** | Structural JSON schema inference engine with recursive type unification | `cd json-schema-infer && python3 -W error -m unittest discover tests` |
| **`jwt-audit-toolkit`** | JWT security auditor analyzing weak algorithms, signature bypass, and key confusion | `cd jwt-audit-toolkit && python3 -W error -m unittest discover tests` |
| **`log-anomaly-detector`** | Statistical log anomaly detector using z-score and moving average windows | `cd log-anomaly-detector && python3 -W error -m unittest discover tests` |
| **`markdown-link-auditor`** | Async markdown link validator with broken anchor and redirect tracing | `cd markdown-link-auditor && python3 -W error -m unittest discover tests` |
| **`math-video-engine`** | Programmatic mathematical animation engine for calculus, Fourier, and Goldbach | `cd math-video-engine && python3 -m unittest discover tests` |
| **`pcap-flow-summarizer`** | Packet capture (PCAP) flow reconstructor and TCP conversation aggregator | `cd pcap-flow-summarizer && python3 -W error -m unittest discover tests` |
| **`pra-containment`** | Probabilistic risk assessment (PRA) model with Copula dependency modeling | `cd pra-containment && python3 -W error -m unittest discover tests` |
| **`regex-bench-fuzzer`** | ReDoS fuzzer evaluating exponential catastrophic backtracking in regular expressions | `cd regex-bench-fuzzer && python3 -W error -m unittest discover tests` |
| **`sandbox-audit-guard`** | Static security sandbox auditor with AST taint tracking and Merkle integrity trees | `cd sandbox-audit-guard && python3 -W error -m unittest discover tests` |
| **`sqlite-vault-kv`** | Encrypted key-value store backed by SQLite with AES-GCM and PBKDF2 key derivation | `cd sqlite-vault-kv && python3 -W error -m unittest discover tests` |
| **`sys-metric-daemon`** | Real-time system metric daemon with Welford variance streaming statistics | `cd sys-metric-daemon && python3 -W error -m unittest discover tests` |

---

## 4. Undergraduate CS Foundations Archive

Original coursework and language studies preserved for reference:

- **Algorithms & Data Structures (`AlgAndDS/`, `ACSL/`):** C/C++ implementations of BST, Segment Trees, Dijkstra, MST, Topological Sort, DP (Matrix Chain, Rod Cutting, Assembly Line), Huffman coding, Fast Inverse Square Root.
- **Systems & Languages (`rustStudy/`, `goStudy/`, `Python/`, `Java/`, `KopringBootAws/`, `Flutter/`):** Rust ownership/borrowing, Go basics, Kotlin/Spring Boot/AWS backend services, Java OOP.
- **Web & Blockchain (`Web/`, `BLCN/`):** HTML/CSS/JS, TypeScript, React, Vue, Node.js/Express, Django, basic proof-of-work blockchain prototypes.
- **Machine Learning (`DeepLearning/`):** Introductory neural network notebooks and LSTM loss experiments.

See [CHANGELOG.md](CHANGELOG.md) for release history.
