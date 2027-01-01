# TIL — Computer Science & Systems Engineering Research Archive

[![Top Langs](https://github-stats-extended.vercel.app/api?username=Omakasekim)](https://github.com/stats-organization/github-stats-extended)
![](https://tokei.rs/b1/github/omakasekim/TIL)
[![한국어 문서](https://img.shields.io/badge/docs-한국어-0F172A?style=flat-square)](README.ko.md)

A comprehensive, self-contained computer science and systems engineering archive containing **185 runnable Proof-of-Concept technical reports** under [`Reports/`](Reports/) spanning **Undergraduate Year 3 through PhD Year 5** (20 modules per academic year + 5 Linux kernel research deep-dives), **21 standalone CLI tools**, and undergraduate CS foundations.

Every report in [`Reports/`](Reports/) uses **zero external dependencies** (Python 3 standard library only), includes a runnable `poc.py`, a `-W error` `unittest` suite (`test_poc.py`), Mermaid architecture diagrams, and auto-generated SVG benchmark charts (**371 SVG charts total**).

```bash
# Run all 185 PoCs, regenerate all 371 SVG charts, and verify all -W error test suites in parallel
python3 scripts/verify_all.py
```

---

## 1. Technical Reports (`Reports/` — 185 Modules)

All reports live directly under `Reports/<topic-slug>/` with their academic level recorded inside each `README.md`. Expand any level below to browse all modules:

<details open>
<summary><strong>Kernel Systems Research Deep-Dives (5)</strong></summary>

| Report | Level | Charts | Path |
| :--- | :--- | ---: | :--- |
| **Linux Kernel `v6.17–v7.2`: CPU Mitigations Grouping & Proxy Execution** | Master's Year 2 / Kernel Systems Research | 3 SVG | [`Reports/01-kernel-mitigations-proxy-exec/`](Reports/01-kernel-mitigations-proxy-exec/README.md) |
| **LUF (Lazy Unmap Flush): Deferred TLB Shootdowns for Tiered DRAM + CXL Memory** | PhD Year 1 / Kernel Memory Systems Research | 2 SVG | [`Reports/02-luf-lazy-unmap-flush/`](Reports/02-luf-lazy-unmap-flush/README.md) |
| **GlusterFS in the Kernel (`glfs.ko`): Zero-Server-Change FUSE-to-Kernel Porting** | Master's Year 2 / Kernel Filesystems & Storage Research | 2 SVG | [`Reports/03-glusterfs-kernel-glfs/`](Reports/03-glusterfs-kernel-glfs/README.md) |
| **eBPF Systems Architecture: Verifier Diagnostics, Runtime Live-Patching, `netkit` & `bpf_arena`** | PhD Year 1 / Kernel Programmability & Security Research | 3 SVG | [`Reports/04-ebpf-2026-runtime-verifier-netkit/`](Reports/04-ebpf-2026-runtime-verifier-netkit/README.md) |
| **Coverage-Guided Linux Kernel Fuzzing (`syzkaller`, `KCOV` & `KASAN`)** | Master's Year 2 / Kernel Security & Fuzzing Research | 2 SVG | [`Reports/05-syzkaller-coverage-guided-fuzzing/`](Reports/05-syzkaller-coverage-guided-fuzzing/README.md) |

</details>

<details>
<summary><strong>Undergraduate Year 3 (20)</strong></summary>

| Report | Level | Charts | Path |
| :--- | :--- | ---: | :--- |
| **Computer Architecture: Pipeline Forwarding, Branch Prediction & Cache Associativity** | Undergraduate Year 3 (Computer Science) | 2 SVG | [`Reports/computer-architecture-cache-pipeline/`](Reports/computer-architecture-cache-pipeline/README.md) |
| **Computer Graphics: 3D Ray-Sphere Intersection & Bounding Volume Hierarchy (BVH)** | Undergraduate Year 3 (Computer Science) | 2 SVG | [`Reports/computer-graphics-raytracing-bvh/`](Reports/computer-graphics-raytracing-bvh/README.md) |
| **Computer Networks: TCP Congestion Control & OSPF Routing** | Undergraduate Year 3 (Computer Science) | 2 SVG | [`Reports/computer-networks-tcp-congestion/`](Reports/computer-networks-tcp-congestion/README.md) |
| **Concurrency Primitives: Mesa Monitor, Writer-Preferring RWLock & Reusable Barrier** | Undergraduate Year 3 (Computer Science) | 2 SVG | [`Reports/concurrency-monitors-rwlock-barrier/`](Reports/concurrency-monitors-rwlock-barrier/README.md) |
| **Modern Cryptography: Pure-Python AES-128-GCM (AEAD) & RSA-OAEP (SHA-256)** | Undergraduate Year 3 (Computer Science) | 2 SVG | [`Reports/cryptography-aes-gcm-rsa-oaep/`](Reports/cryptography-aes-gcm-rsa-oaep/README.md) |
| **Deadlock Avoidance & Detection: Banker's Algorithm vs. Wait-For Graph** | Undergraduate Year 3 (Computer Science) | 2 SVG | [`Reports/deadlock-bankers-waitfor-graph/`](Reports/deadlock-bankers-waitfor-graph/README.md) |
| **DNS Infrastructure: Hierarchical Recursive Resolver, TTL Cache & Consistent Hashing** | Undergraduate Year 3 (Computer Science) | 2 SVG | [`Reports/dns-caching-consistent-resolver/`](Reports/dns-caching-consistent-resolver/README.md) |
| **Dynamic Programming & String Matching: KMP, Boyer-Moore & Levenshtein Edit Distance** | Undergraduate Year 3 (Computer Science) | 2 SVG | [`Reports/dynamic-programming-string-matching/`](Reports/dynamic-programming-string-matching/README.md) |
| **Filesystem Internals: POSIX Inodes & Write-Ahead Journaling (WAL)** | Undergraduate Year 3 (Computer Science) | 2 SVG | [`Reports/filesystem-inode-journaling/`](Reports/filesystem-inode-journaling/README.md) |
| **Graph Algorithms: Max-Flow (Edmonds-Karp vs. Dinic's) & Min-Cut Duality** | Undergraduate Year 3 (Computer Science) | 2 SVG | [`Reports/graph-algorithms-maxflow-mincut/`](Reports/graph-algorithms-maxflow-mincut/README.md) |
| **Information Theory & Lossless Compression: Shannon Entropy, Huffman & LZ77** | Undergraduate Year 3 (Computer Science) | 2 SVG | [`Reports/information-theory-huffman-lz77/`](Reports/information-theory-huffman-lz77/README.md) |
| **Compilers Front-End: Deterministic Lexer, LL(1) & LR(0) Parsers** | Undergraduate Year 3 (Computer Science) | 2 SVG | [`Reports/lexical-parsing-ll1-lr0/`](Reports/lexical-parsing-ll1-lr0/README.md) |
| **Numerical Linear Algebra: Partial-Pivoting LU, Gram-Schmidt QR & Jacobi SVD** | Undergraduate Year 3 (Computer Science) | 2 SVG | [`Reports/linear-algebra-lu-qr-svd/`](Reports/linear-algebra-lu-qr-svd/README.md) |
| **Memory Allocators: Buddy System, Slab Cache & First-Fit Free-List** | Undergraduate Year 3 (Computer Science) | 2 SVG | [`Reports/memory-allocators-buddy-slab/`](Reports/memory-allocators-buddy-slab/README.md) |
| **Network Routing: Distance-Vector Poison Reverse & BGP Path-Vector** | Undergraduate Year 3 (Computer Science) | 2 SVG | [`Reports/network-routing-bgp-distance-vector/`](Reports/network-routing-bgp-distance-vector/README.md) |
| **Operating Systems: CPU Scheduling & Lock Synchronization** | Undergraduate Year 3 (Computer Science) | 2 SVG | [`Reports/operating-systems-scheduling-sync/`](Reports/operating-systems-scheduling-sync/README.md) |
| **Database Internals: B+Tree Index & Relational Algebra Join Strategies** | Undergraduate Year 3 (Computer Science) | 2 SVG | [`Reports/relational-algebra-btree-index/`](Reports/relational-algebra-btree-index/README.md) |
| **Software Engineering: Property-Based Testing, Shrinking & Mutation Testing** | Undergraduate Year 3 (Computer Science) | 2 SVG | [`Reports/software-engineering-property-testing/`](Reports/software-engineering-property-testing/README.md) |
| **Theory of Computation: Hopcroft DFA Minimization & 2-SAT vs. 3-SAT** | Undergraduate Year 3 (Computer Science) | 2 SVG | [`Reports/theory-automata-complexity/`](Reports/theory-automata-complexity/README.md) |
| **Virtual Machines: Stack-Based Bytecode Compiler & VM vs. AST Tree-Walker** | Undergraduate Year 3 (Computer Science) | 2 SVG | [`Reports/virtual-machines-bytecode-interpreter/`](Reports/virtual-machines-bytecode-interpreter/README.md) |

</details>

<details>
<summary><strong>Undergraduate Year 4 (20)</strong></summary>

| Report | Level | Charts | Path |
| :--- | :--- | ---: | :--- |
| **Advanced Compilers: Graph Coloring vs. Linear Scan Register Allocation** | Undergraduate Year 4 (Computer Science) | 2 SVG | [`Reports/advanced-compilers-register-allocation/`](Reports/advanced-compilers-register-allocation/README.md) |
| **Computer Vision: Direct 2D Convolution vs. `im2col` GEMM vs. Separable 1D Factorization** | Undergraduate Year 4 (Computer Science) | 2 SVG | [`Reports/computer-vision-convolution-im2col/`](Reports/computer-vision-convolution-im2col/README.md) |
| **Container Isolation: Linux Namespaces, cgroups v2 & seccomp-BPF** | Undergraduate Year 4 (Computer Science) | 2 SVG | [`Reports/container-isolation-namespaces-cgroups/`](Reports/container-isolation-namespaces-cgroups/README.md) |
| **Database Query Optimizer: System-R Dynamic Programming vs. Greedy Join Ordering** | Undergraduate Year 4 (Computer Science) | 2 SVG | [`Reports/database-query-optimizer-join-order/`](Reports/database-query-optimizer-join-order/README.md) |
| **Database Recovery: ARIES Write-Ahead Logging (WAL) & 3-Phase Crash Recovery** | Undergraduate Year 4 (Computer Science) | 2 SVG | [`Reports/database-recovery-aries-wal/`](Reports/database-recovery-aries-wal/README.md) |
| **Distributed RPC: Circuit Breakers, Exponential Backoff & Retry Storms** | Undergraduate Year 4 (Computer Science) | 2 SVG | [`Reports/distributed-rpc-circuit-breaker/`](Reports/distributed-rpc-circuit-breaker/README.md) |
| **Embedded RTOS: Rate Monotonic Scheduling (RMS) vs. Earliest Deadline First (EDF)** | Undergraduate Year 4 (Computer Science) | 2 SVG | [`Reports/embedded-rtos-edf-rms/`](Reports/embedded-rtos-edf-rms/README.md) |
| **Garbage Collection: Stop-the-World Mark-and-Sweep vs. Generational GC** | Undergraduate Year 4 (Computer Science) | 2 SVG | [`Reports/garbage-collection-mark-sweep-generational/`](Reports/garbage-collection-mark-sweep-generational/README.md) |
| **GPU Architecture: SIMT Warp Divergence & Global Memory Coalescing** | Undergraduate Year 4 (Computer Science) | 2 SVG | [`Reports/gpu-architecture-warp-divergence-coalescing/`](Reports/gpu-architecture-warp-divergence-coalescing/README.md) |
| **Machine Learning: CART Decision Trees, Random Forests & Gradient Boosted Trees (GBDT)** | Undergraduate Year 4 (Computer Science) | 2 SVG | [`Reports/machine-learning-decision-trees-gbdt/`](Reports/machine-learning-decision-trees-gbdt/README.md) |
| **Machine Learning Optimization: SGD, Momentum, RMSProp & Adam** | Undergraduate Year 4 (Computer Science) | 2 SVG | [`Reports/machine-learning-gradient-descent-adam/`](Reports/machine-learning-gradient-descent-adam/README.md) |
| **Network Security: TLS 1.3 (RFC 8446) Handshake & HKDF Key Schedule** | Undergraduate Year 4 (Computer Science) | 2 SVG | [`Reports/network-security-tls13-handshake/`](Reports/network-security-tls13-handshake/README.md) |
| **Natural Language Processing: Byte-Pair Encoding (BPE) & Okapi BM25 Retrieval** | Undergraduate Year 4 (Computer Science) | 2 SVG | [`Reports/nlp-bpe-tokenizer-bm25/`](Reports/nlp-bpe-tokenizer-bm25/README.md) |
| **Numerical Optimization: Tableau Simplex Method & Linear Programming Duality** | Undergraduate Year 4 (Computer Science) | 2 SVG | [`Reports/numerical-optimization-simplex-lp/`](Reports/numerical-optimization-simplex-lp/README.md) |
| **Observability: Distributed Tracing (W3C TraceContext) & HDR Histograms** | Undergraduate Year 4 (Computer Science) | 2 SVG | [`Reports/observability-distributed-tracing-hdr/`](Reports/observability-distributed-tracing-hdr/README.md) |
| **Operating Systems: `io_uring` vs. `epoll` vs. Blocking Thread I/O** | Undergraduate Year 4 (Computer Science) | 2 SVG | [`Reports/operating-systems-io-uring-epoll/`](Reports/operating-systems-io-uring-epoll/README.md) |
| **Parallel Computing: Amdahl's Law, Gustafson's Law & MapReduce Combiners** | Undergraduate Year 4 (Computer Science) | 2 SVG | [`Reports/parallel-computing-amdahl-gustafson-mapreduce/`](Reports/parallel-computing-amdahl-gustafson-mapreduce/README.md) |
| **Probabilistic Data Structures: HyperLogLog (HLL) & Count-Min Sketch (CMS)** | Undergraduate Year 4 (Computer Science) | 2 SVG | [`Reports/probabilistic-data-structures-hll-cms/`](Reports/probabilistic-data-structures-hll-cms/README.md) |
| **Search Engines: Delta + VByte Compressed Inverted Index & Skip Pointers** | Undergraduate Year 4 (Computer Science) | 2 SVG | [`Reports/search-engines-inverted-index-skip/`](Reports/search-engines-inverted-index-skip/README.md) |
| **Web Security: CSP Level 3, CSRF & SSRF Defense-in-Depth Verifier** | Undergraduate Year 4 (Computer Science) | 2 SVG | [`Reports/web-security-csp-csrf-ssrf-verifier/`](Reports/web-security-csp-csrf-ssrf-verifier/README.md) |

</details>

<details>
<summary><strong>Master's Year 1 (20)</strong></summary>

| Report | Level | Charts | Path |
| :--- | :--- | ---: | :--- |
| **Graduate OS & Virtual Memory: 4-Level Radix Tables, THP & Multi-Gen LRU (MGLRU)** | Master's Year 1 | 2 SVG | [`Reports/advanced-os-virtual-memory/`](Reports/advanced-os-virtual-memory/README.md) |
| **Approximation Algorithms: Vertex Cover & Metric TSP** | Master's Year 1 | 2 SVG | [`Reports/algorithms-approximation-vertex-cover-tsp/`](Reports/algorithms-approximation-vertex-cover-tsp/README.md) |
| **Streaming Algorithms: Reservoir Sampling, Misra-Gries & Count-Min Sketch** | Master's Year 1 | 2 SVG | [`Reports/algorithms-streaming-reservoir-misra-gries/`](Reports/algorithms-streaming-reservoir-misra-gries/README.md) |
| **Points-To Analysis: Andersen's vs. Steensgaard's Algorithm** | Master's Year 1 | 2 SVG | [`Reports/compilers-points-to-andersen-steensgaard/`](Reports/compilers-points-to-andersen-steensgaard/README.md) |
| **Graduate Compilers & Static Analysis: SSA Construction & Interval Abstract Interpretation** | Master's Year 1 | 2 SVG | [`Reports/compilers-static-analysis/`](Reports/compilers-static-analysis/README.md) |
| **Hindley-Milner Type Inference (Algorithm W)** | Master's Year 1 | 2 SVG | [`Reports/compilers-type-inference-hindley-milner/`](Reports/compilers-type-inference-hindley-milner/README.md) |
| **Graduate Database & Storage Internals: LSM-Tree Amplification & MVCC Snapshot Isolation** | Master's Year 1 | 2 SVG | [`Reports/database-storage-internals/`](Reports/database-storage-internals/README.md) |
| **Columnar Storage & Vectorized Query Execution** | Master's Year 1 | 2 SVG | [`Reports/databases-columnar-vectorized-execution/`](Reports/databases-columnar-vectorized-execution/README.md) |
| **Distributed Transactions: 2PC, 3PC & Saga Pattern** | Master's Year 1 | 2 SVG | [`Reports/databases-distributed-2pc-3pc-saga/`](Reports/databases-distributed-2pc-3pc-saga/README.md) |
| **Conflict-Free Replicated Data Types (State, Op & Delta CRDTs)** | Master's Year 1 | 2 SVG | [`Reports/distributed-crdt-state-op/`](Reports/distributed-crdt-state-op/README.md) |
| **Distributed Consensus: Single-Decree Paxos & Multi-Paxos** | Master's Year 1 | 2 SVG | [`Reports/distributed-paxos-multi-paxos/`](Reports/distributed-paxos-multi-paxos/README.md) |
| **Graduate Distributed Systems: Raft Consensus, Vector Clocks & Consistent Hashing** | Master's Year 1 | 2 SVG | [`Reports/distributed-systems-consensus/`](Reports/distributed-systems-consensus/README.md) |
| **Kernel RCU (Read-Copy-Update) & Quiescent-State Reclamation** | Master's Year 1 | 2 SVG | [`Reports/kernel-rcu-read-copy-update/`](Reports/kernel-rcu-read-copy-update/README.md) |
| **Bayesian Inference: Metropolis-Hastings MCMC vs. Hamiltonian Monte Carlo (HMC)** | Master's Year 1 | 2 SVG | [`Reports/ml-bayesian-inference-mcmc-hmc/`](Reports/ml-bayesian-inference-mcmc-hmc/README.md) |
| **Reinforcement Learning: SARSA, Q-Learning & Expected SARSA** | Master's Year 1 | 2 SVG | [`Reports/ml-reinforcement-learning-qlearning-td/`](Reports/ml-reinforcement-learning-qlearning-td/README.md) |
| **QUIC 0-RTT Handshake & Head-of-Line (HoL) Blocking Elimination** | Master's Year 1 | 2 SVG | [`Reports/networking-quic-0rtt-head-of-line/`](Reports/networking-quic-0rtt-head-of-line/README.md) |
| **SDN Data Plane: OpenFlow Match-Action & P4 Pipeline Classification** | Master's Year 1 | 2 SVG | [`Reports/networking-sdn-openflow-p4-match/`](Reports/networking-sdn-openflow-p4-match/README.md) |
| **Control-Flow Integrity (CFI), Shadow Stack & ROP Defense** | Master's Year 1 | 2 SVG | [`Reports/security-cfi-shadow-stack-rop/`](Reports/security-cfi-shadow-stack-rop/README.md) |
| **Automated Bug Finding: Random Fuzzing, Greybox Fuzzing & Concolic Execution** | Master's Year 1 | 2 SVG | [`Reports/security-fuzzing-symbolic-concolic/`](Reports/security-fuzzing-symbolic-concolic/README.md) |
| **Graduate Systems Security & Applied Cryptography: Side-Channels, Merkle Proofs & Threshold Sharing** | Master's Year 1 | 2 SVG | [`Reports/systems-security-cryptography/`](Reports/systems-security-cryptography/README.md) |

</details>

<details>
<summary><strong>Master's Year 2 (20)</strong></summary>

| Report | Level | Charts | Path |
| :--- | :--- | ---: | :--- |
| **Algorithms: External-Memory & Cache-Oblivious Layouts (vEB Tree & Transpose)** | Master's Year 2 | 2 SVG | [`Reports/algorithms-external-memory-cache-oblivious/`](Reports/algorithms-external-memory-cache-oblivious/README.md) |
| **Algorithms: Succinct Data Structures — Wavelet Tree & FM-Index** | Master's Year 2 | 2 SVG | [`Reports/algorithms-succinct-wavelet-tree-fmindex/`](Reports/algorithms-succinct-wavelet-tree-fmindex/README.md) |
| **Compilers: Polyhedral Loop Tiling & Cache Locality Optimization** | Master's Year 2 | 2 SVG | [`Reports/compilers-polyhedral-loop-tiling/`](Reports/compilers-polyhedral-loop-tiling/README.md) |
| **Compilers: WebAssembly Linear Memory Sandboxing & Software Fault Isolation (SFI)** | Master's Year 2 | 2 SVG | [`Reports/compilers-wasm-sandboxing-sfi/`](Reports/compilers-wasm-sandboxing-sfi/README.md) |
| **Databases: Adaptive Radix Tree (ART) vs. Fixed-256 Trie** | Master's Year 2 | 2 SVG | [`Reports/databases-adaptive-radix-tree-art/`](Reports/databases-adaptive-radix-tree-art/README.md) |
| **Databases: Learned Indexes (2-Stage RMI) vs. B+Tree** | Master's Year 2 | 2 SVG | [`Reports/databases-learned-indexes-rmi/`](Reports/databases-learned-indexes-rmi/README.md) |
| **Distributed Systems: SWIM Gossip & Failure Detection** | Master's Year 2 | 2 SVG | [`Reports/distributed-gossip-swim-failure-detection/`](Reports/distributed-gossip-swim-failure-detection/README.md) |
| **Distributed Systems: Spanner TrueTime & External Consistency** | Master's Year 2 | 2 SVG | [`Reports/distributed-spanner-truetime-external-consistency/`](Reports/distributed-spanner-truetime-external-consistency/README.md) |
| **Formal Methods: TLA+ Explicit-State Model Checking (BFS & Symmetry Reduction)** | Master's Year 2 | 2 SVG | [`Reports/formal-methods-tla-model-checking-bfs/`](Reports/formal-methods-tla-model-checking-bfs/README.md) |
| **Machine Learning Systems: Autograd, FlashAttention Tiling & INT8 Quantization** | Master's Year 2 | 2 SVG | [`Reports/machine-learning-systems/`](Reports/machine-learning-systems/README.md) |
| **ML Systems: KV-Cache PagedAttention & Copy-on-Write Prefix Sharing** | Master's Year 2 | 2 SVG | [`Reports/ml-systems-kv-cache-paged-attention/`](Reports/ml-systems-kv-cache-paged-attention/README.md) |
| **ML Systems: LoRA (Low-Rank Adaptation) vs. Full Fine-Tuning** | Master's Year 2 | 2 SVG | [`Reports/ml-systems-lora-low-rank-adaptation/`](Reports/ml-systems-lora-low-rank-adaptation/README.md) |
| **ML Systems: Lossless Speculative Decoding via Rejection Sampling** | Master's Year 2 | 2 SVG | [`Reports/ml-systems-speculative-decoding/`](Reports/ml-systems-speculative-decoding/README.md) |
| **Networking: DPDK Poll Mode Driver (PMD) vs. Kernel Interrupt Stack** | Master's Year 2 | 2 SVG | [`Reports/networking-dpdk-poll-mode-driver/`](Reports/networking-dpdk-poll-mode-driver/README.md) |
| **Networking: RDMA / RoCEv2 Zero-Copy Kernel Bypass vs. Kernel TCP/IP** | Master's Year 2 | 2 SVG | [`Reports/networking-rdma-roce-zero-copy/`](Reports/networking-rdma-roce-zero-copy/README.md) |
| **Parallel & Lock-Free Concurrency: ABA, Epoch Reclamation & MESI False Sharing** | Master's Year 2 | 2 SVG | [`Reports/parallel-lockfree-concurrency/`](Reports/parallel-lockfree-concurrency/README.md) |
| **Security: CHERI Capability Hardware & 128-Bit Fat Pointers** | Master's Year 2 | 2 SVG | [`Reports/security-capability-cheri-fat-pointers/`](Reports/security-capability-cheri-fat-pointers/README.md) |
| **Security: Trusted Execution Environments (SGX Enclave Isolation & Attestation)** | Master's Year 2 | 2 SVG | [`Reports/security-tee-sgx-attestation-enclave/`](Reports/security-tee-sgx-attestation-enclave/README.md) |
| **Storage Systems: NVMe Zoned Namespaces (ZNS) vs. Conventional FTL SSD** | Master's Year 2 | 2 SVG | [`Reports/storage-nvme-zns-io-scheduling/`](Reports/storage-nvme-zns-io-scheduling/README.md) |
| **Hardware Virtualization: EPT 2D Nested Paging, PWC & Huge Pages** | Master's Year 2 | 2 SVG | [`Reports/virtualization-ept-nested-paging/`](Reports/virtualization-ept-nested-paging/README.md) |

</details>

<details>
<summary><strong>PhD Year 1 (20)</strong></summary>

| Report | Level | Charts | Path |
| :--- | :--- | ---: | :--- |
| **Byzantine Fault Tolerance: PBFT ($O(n^2)$) vs. HotStuff ($O(n)$) Consensus** | PhD Year 1 | 2 SVG | [`Reports/byzantine-fault-tolerance-pbft-hotstuff/`](Reports/byzantine-fault-tolerance-pbft-hotstuff/README.md) |
| **Differential Privacy: Laplace Mechanism & Rényi Differential Privacy (RDP) Accountant** | PhD Year 1 | 2 SVG | [`Reports/differential-privacy-laplace-rdp/`](Reports/differential-privacy-laplace-rdp/README.md) |
| **Distributed Deterministic Databases: Calvin Sequencer vs. 2PL + 2PC** | PhD Year 1 | 2 SVG | [`Reports/distributed-deterministic-databases-calvin/`](Reports/distributed-deterministic-databases-calvin/README.md) |
| **Byzantine Quorum Systems: Dissemination Quorums ($3f+1$) vs. Masking Quorums ($4f+1$)** | PhD Year 1 | 2 SVG | [`Reports/distributed-state-machine-byzantine-quorum/`](Reports/distributed-state-machine-byzantine-quorum/README.md) |
| **Formal Verification: CDCL SAT Solver, 1-UIP Clause Learning & RUP Proof Checking** | PhD Year 1 | 2 SVG | [`Reports/formal-verification-smt-cdcl/`](Reports/formal-verification-smt-cdcl/README.md) |
| **Homomorphic Encryption: BFV-Style Ring-LWE Scheme & Multiplicative Noise Budget** | PhD Year 1 | 2 SVG | [`Reports/homomorphic-encryption-bfv-noise-budget/`](Reports/homomorphic-encryption-bfv-noise-budget/README.md) |
| **Information Flow Control: Volpano-Smith Security Type System & Noninterference** | PhD Year 1 | 1 SVG | [`Reports/information-flow-noninterference-taint/`](Reports/information-flow-noninterference-taint/README.md) |
| **ML Theory: Neural Tangent Kernel (NTK) Infinite-Width Limit & Lazy Training** | PhD Year 1 | 2 SVG | [`Reports/ml-theory-neural-tangent-kernel-ntk/`](Reports/ml-theory-neural-tangent-kernel-ntk/README.md) |
| **ML Theory: PAC Learning, VC-Dimension vs. Empirical Rademacher Complexity** | PhD Year 1 | 2 SVG | [`Reports/ml-theory-pac-vc-rademacher-bounds/`](Reports/ml-theory-pac-vc-rademacher-bounds/README.md) |
| **Secure Multi-Party Computation: Yao's Garbled Circuits (Free-XOR) & 1-out-of-2 OT** | PhD Year 1 | 2 SVG | [`Reports/mpc-garbled-circuits-yao-ot/`](Reports/mpc-garbled-circuits-yao-ot/README.md) |
| **Oblivious RAM: Path ORAM Tree, Stash Eviction & Access-Pattern Indistinguishability** | PhD Year 1 | 2 SVG | [`Reports/oblivious-ram-path-oram/`](Reports/oblivious-ram-path-oram/README.md) |
| **Post-Quantum Lattice Cryptography: Ring-LWE Encryption & Negacyclic NTT** | PhD Year 1 | 2 SVG | [`Reports/post-quantum-lattice-ring-lwe-ntt/`](Reports/post-quantum-lattice-ring-lwe-ntt/README.md) |
| **Program Synthesis: CEGIS & Observational-Equivalence SyGuS Enumeration** | PhD Year 1 | 2 SVG | [`Reports/program-synthesis-cegis-sygus/`](Reports/program-synthesis-cegis-sygus/README.md) |
| **Quantum Computing: Pure-Python Statevector Simulator (Grover's Search & QFT)** | PhD Year 1 | 2 SVG | [`Reports/quantum-computing-grover-qft-sim/`](Reports/quantum-computing-grover-qft-sim/README.md) |
| **Randomized Algorithms: Karger-Stein Min-Cut & Johnson-Lindenstrauss Projection** | PhD Year 1 | 2 SVG | [`Reports/randomized-algorithms-karger-mincut-jl/`](Reports/randomized-algorithms-karger-mincut-jl/README.md) |
| **SMT Theory Solver: Congruence Closure for QF_EUF (Uninterpreted Functions)** | PhD Year 1 | 2 SVG | [`Reports/smt-congruence-closure-euf/`](Reports/smt-congruence-closure-euf/README.md) |
| **SMT Theory Solver: Exact Rational Simplex for QF_LRA (Dutertre-de Moura)** | PhD Year 1 | 2 SVG | [`Reports/smt-simplex-linear-real-arithmetic/`](Reports/smt-simplex-linear-real-arithmetic/README.md) |
| **Static Analysis: Interval Domain vs. Octagon Domain (DBM) Abstract Interpretation** | PhD Year 1 | 2 SVG | [`Reports/static-analysis-polyhedra-octagon-domain/`](Reports/static-analysis-polyhedra-octagon-domain/README.md) |
| **Verified Compilers: Translation Validation via Symbolic Polynomial Equivalence** | PhD Year 1 | 2 SVG | [`Reports/verified-compilers-translation-validation/`](Reports/verified-compilers-translation-validation/README.md) |
| **Zero-Knowledge Proofs: R1CS Circuits, Fiat-Shamir Schnorr & FRI Folding** | PhD Year 1 | 2 SVG | [`Reports/zero-knowledge-proofs-fri-r1cs/`](Reports/zero-knowledge-proofs-fri-r1cs/README.md) |

</details>

<details>
<summary><strong>PhD Year 2 (20)</strong></summary>

| Report | Level | Charts | Path |
| :--- | :--- | ---: | :--- |
| **Asynchronous BFT Consensus (HoneyBadgerBFT: RBC + Common-Coin ABA + ACS)** | PhD Year 2 | 2 SVG | [`Reports/distributed-asynchronous-bft-honeybadger/`](Reports/distributed-asynchronous-bft-honeybadger/README.md) |
| **DAG-Based BFT Consensus (Narwhal Mempool + Bullshark Ordering)** | PhD Year 2 | 2 SVG | [`Reports/distributed-dag-bft-narwhal-bullshark/`](Reports/distributed-dag-bft-narwhal-bullshark/README.md) |
| **Distributed ML Collective Communication: Ring AllReduce vs Tree vs PS** | PhD Year 2 | 2 SVG | [`Reports/ml-systems-ring-allreduce-collective/`](Reports/ml-systems-ring-allreduce-collective/README.md) |
| **Megatron-LM 1D Tensor Parallelism (Column & Row-Parallel MLP)** | PhD Year 2 | 2 SVG | [`Reports/ml-systems-tensor-parallelism-megatron/`](Reports/ml-systems-tensor-parallelism-megatron/README.md) |
| **Post-Quantum Hash-Based Signatures (XMSS / WOTS+ / Merkle)** | PhD Year 2 | 2 SVG | [`Reports/pqc-hash-based-signatures-xmss-merkle/`](Reports/pqc-hash-based-signatures-xmss-merkle/README.md) |
| **Supersingular Elliptic Curve Isogeny Graphs & CGL Hash Walk** | PhD Year 2 | 2 SVG | [`Reports/pqc-isogeny-supersingular-walk/`](Reports/pqc-isogeny-supersingular-walk/README.md) |
| **Post-Quantum Lattice Basis Reduction (LLL & BKZ-$\beta$)** | PhD Year 2 | 2 SVG | [`Reports/pqc-lattice-bkz-lll-basis-reduction/`](Reports/pqc-lattice-bkz-lll-basis-reduction/README.md) |
| **Quantum Error Correction: Planar Surface Code & MWPM Decoder** | PhD Year 2 | 2 SVG | [`Reports/quantum-error-correction-surface-code/`](Reports/quantum-error-correction-surface-code/README.md) |
| **Heterogeneous CXL.cache / CXL.mem Coherence (MESI + Bias Modes)** | PhD Year 2 | 2 SVG | [`Reports/systems-heterogeneous-cxl-coherence-mesi/`](Reports/systems-heterogeneous-cxl-coherence-mesi/README.md) |
| **Linux Kernel eBPF Verifier Abstract Domain (`tnum` + Interval Product)** | PhD Year 2 | 2 SVG | [`Reports/systems-kernel-ebpf-abstract-domain-tnum/`](Reports/systems-kernel-ebpf-abstract-domain-tnum/README.md) |
| **Weak Memory Models (SC vs x86-TSO vs ARMv8) & Litmus Verifier** | PhD Year 2 | 2 SVG | [`Reports/systems-memory-model-tso-arm-litmus/`](Reports/systems-memory-model-tso-arm-litmus/README.md) |
| **seL4-Style Capability Microkernel & Fastpath Synchronous IPC** | PhD Year 2 | 2 SVG | [`Reports/systems-microkernel-capability-sel4-ipc/`](Reports/systems-microkernel-capability-sel4-ipc/README.md) |
| **Bounded Model Checking (BMC) & $k$-Induction with DPLL SAT** | PhD Year 2 | 2 SVG | [`Reports/verification-bounded-model-checking-k-induction/`](Reports/verification-bounded-model-checking-k-induction/README.md) |
| **Bidirectional Dependent Type Checking with Normalization-by-Evaluation** | PhD Year 2 | 2 SVG | [`Reports/verification-dependent-types-bidirectional/`](Reports/verification-dependent-types-bidirectional/README.md) |
| **Separation Logic: Symbolic Heap Entailment & Frame Inference** | PhD Year 2 | 2 SVG | [`Reports/verification-separation-logic-heap-entailment/`](Reports/verification-separation-logic-heap-entailment/README.md) |
| **Superoptimization via E-Graphs & Equality Saturation** | PhD Year 2 | 2 SVG | [`Reports/verification-superoptimization-egraphs-eqsat/`](Reports/verification-superoptimization-egraphs-eqsat/README.md) |
| **Nova-Style IVC & Relaxed R1CS Folding Scheme** | PhD Year 2 | 2 SVG | [`Reports/zk-ivc-folding-nova-relaxed-r1cs/`](Reports/zk-ivc-folding-nova-relaxed-r1cs/README.md) |
| **Lookup Arguments: Plookup vs LogUp (Logarithmic Derivatives)** | PhD Year 2 | 2 SVG | [`Reports/zk-lookup-arguments-logup-plookup/`](Reports/zk-lookup-arguments-logup-plookup/README.md) |
| **PLONK Arithmetization & Permutation Grand-Product Argument** | PhD Year 2 | 2 SVG | [`Reports/zk-plonk-permutation-grand-product/`](Reports/zk-plonk-permutation-grand-product/README.md) |
| **Multilinear Sumcheck Protocol (Interactive & Fiat-Shamir)** | PhD Year 2 | 2 SVG | [`Reports/zk-sumcheck-protocol-multilinear/`](Reports/zk-sumcheck-protocol-multilinear/README.md) |

</details>

<details>
<summary><strong>PhD Year 3 (20)</strong></summary>

| Report | Level | Charts | Path |
| :--- | :--- | ---: | :--- |
| **EPaxos (Egalitarian Paxos): Leaderless Consensus & Dependency Graph Execution** | PhD Year 3 | 2 SVG | [`Reports/distributed-epaxos-leaderless-dependency-graph/`](Reports/distributed-epaxos-leaderless-dependency-graph/README.md) |
| **Verifiable Delay Functions (VDFs): Wesolowski & Pietrzak Proofs** | PhD Year 3 | 2 SVG | [`Reports/distributed-verifiable-delay-functions-vdf/`](Reports/distributed-verifiable-delay-functions-vdf/README.md) |
| **Mixture-of-Experts (MoE): Sparse Top-k Routing, Capacity Factor & Load Balancing** | PhD Year 3 | 2 SVG | [`Reports/ml-systems-moe-sparse-routing-load-balance/`](Reports/ml-systems-moe-sparse-routing-load-balance/README.md) |
| **ZeRO (Zero Redundancy Optimizer): Stages 1/2/3 & Data-Parallel Memory Sharding** | PhD Year 3 | 2 SVG | [`Reports/ml-systems-zero-redundancy-optimizer-sharding/`](Reports/ml-systems-zero-redundancy-optimizer-sharding/README.md) |
| **FALCON / GPV Lattice Trapdoor & Discrete Gaussian Sampling** | PhD Year 3 | 2 SVG | [`Reports/pqc-falcon-gaussian-trapdoor-sampling/`](Reports/pqc-falcon-gaussian-trapdoor-sampling/README.md) |
| **CKKS Homomorphic Encryption: Approximate Arithmetic & Rescaling** | PhD Year 3 | 2 SVG | [`Reports/pqc-fhe-ckks-approximate-rescaling/`](Reports/pqc-fhe-ckks-approximate-rescaling/README.md) |
| **TFHE Functional Bootstrapping & Blind Rotation** | PhD Year 3 | 2 SVG | [`Reports/pqc-fhe-tfhe-blind-rotate-bootstrap/`](Reports/pqc-fhe-tfhe-blind-rotate-bootstrap/README.md) |
| **ML-DSA (CRYSTALS-Dilithium): Fiat-Shamir with Aborts** | PhD Year 3 | 2 SVG | [`Reports/pqc-ml-dsa-dilithium-fiat-shamir-abort/`](Reports/pqc-ml-dsa-dilithium-fiat-shamir-abort/README.md) |
| **Variational Quantum Eigensolver (VQE): Ansatz Expressibility & Barren Plateaus** | PhD Year 3 | 2 SVG | [`Reports/quantum-variational-vqe-ansatz-barren-plateau/`](Reports/quantum-variational-vqe-ansatz-barren-plateau/README.md) |
| **Hardware Speculative Execution: Spectre v1 Bounds-Check Bypass & Mitigations** | PhD Year 3 | 2 SVG | [`Reports/systems-hardware-speculative-spectre-bounds/`](Reports/systems-hardware-speculative-spectre-bounds/README.md) |
| **Persistent Memory (PMEM) Crash Consistency: `CLWB`/`SFENCE` & Undo Logging** | PhD Year 3 | 2 SVG | [`Reports/systems-persistent-memory-crash-consistency-pmem/`](Reports/systems-persistent-memory-crash-consistency-pmem/README.md) |
| **Unikernel vs. MicroVM vs. Container: Boot Latency, Density & Isolation** | PhD Year 3 | 2 SVG | [`Reports/systems-unikernel-vs-microvm-boot-isolation/`](Reports/systems-unikernel-vs-microvm-boot-isolation/README.md) |
| **Constrained Horn Clauses (CHC) & ICE-Learning Invariant Synthesis** | PhD Year 3 | 2 SVG | [`Reports/verification-chc-horn-clause-synthesis/`](Reports/verification-chc-horn-clause-synthesis/README.md) |
| **IC3 / PDR (Property-Directed Reachability) Symbolic Model Checking** | PhD Year 3 | 2 SVG | [`Reports/verification-ic3-pdr-property-directed-reachability/`](Reports/verification-ic3-pdr-property-directed-reachability/README.md) |
| **Probabilistic Model Checking for Discrete-Time Markov Chains (DTMCs)** | PhD Year 3 | 2 SVG | [`Reports/verification-probabilistic-model-checking-dtmc/`](Reports/verification-probabilistic-model-checking-dtmc/README.md) |
| **Relational Verification & Hyperproperties via Self-Composition** | PhD Year 3 | 2 SVG | [`Reports/verification-relational-hyperproperties-self-comp/`](Reports/verification-relational-hyperproperties-self-comp/README.md) |
| **HyperNova: Customizable Constraint Systems (CCS) & Multi-Folding** | PhD Year 3 | 2 SVG | [`Reports/zk-hypernova-ccs-multifolding/`](Reports/zk-hypernova-ccs-multifolding/README.md) |
| **Jolt/Lasso Lookup Argument & Spark Sparse Polynomial Commitment** | PhD Year 3 | 2 SVG | [`Reports/zk-jolt-lasso-spark-sparse-polynomial/`](Reports/zk-jolt-lasso-spark-sparse-polynomial/README.md) |
| **KZG (Kate-Zaverucha-Goldberg) Polynomial Commitment Scheme** | PhD Year 3 | 2 SVG | [`Reports/zk-kzg-kate-polynomial-commitment/`](Reports/zk-kzg-kate-polynomial-commitment/README.md) |
| **Recursive SNARKs & Cycle of Elliptic Curves (Pasta-Style 2-Cycle)** | PhD Year 3 | 2 SVG | [`Reports/zk-recursive-snark-cycle-of-curves/`](Reports/zk-recursive-snark-cycle-of-curves/README.md) |

</details>

<details>
<summary><strong>PhD Year 4 (20)</strong></summary>

| Report | Level | Charts | Path |
| :--- | :--- | ---: | :--- |
| **Geo-Replicated Operation-Based CRDTs (OR-Set) over Causal Stable Broadcast** | PhD Year 4 | 2 SVG | [`Reports/distributed-geo-replicated-crdt-causal-broadcast/`](Reports/distributed-geo-replicated-crdt-causal-broadcast/README.md) |
| **Verifiable Secret Sharing (Feldman VSS) & Pedersen Distributed Key Generation (DKG)** | PhD Year 4 | 2 SVG | [`Reports/distributed-vss-feldman-pedersen-dkg/`](Reports/distributed-vss-feldman-pedersen-dkg/README.md) |
| **Ring Attention & Context Parallelism with Numerically Stable Online Softmax** | PhD Year 4 | 2 SVG | [`Reports/ml-systems-ring-attention-context-parallel/`](Reports/ml-systems-ring-attention-context-parallel/README.md) |
| **Selective State Space Models (Mamba / S6) & Work-Efficient Blelloch Parallel Scan** | PhD Year 4 | 2 SVG | [`Reports/ml-systems-state-space-mamba-parallel-scan/`](Reports/ml-systems-state-space-mamba-parallel-scan/README.md) |
| **Mechanistic Interpretability of Grokking & Weight Decay on Modular Addition** | PhD Year 4 | 2 SVG | [`Reports/ml-theory-mechanistic-grokking-weight-decay/`](Reports/ml-theory-mechanistic-grokking-weight-decay/README.md) |
| **Classic McEliece & Niederreiter PQC: Binary Goppa Codes & Patterson Decoding** | PhD Year 4 | 2 SVG | [`Reports/pqc-code-based-mceliece-goppa-syndrome/`](Reports/pqc-code-based-mceliece-goppa-syndrome/README.md) |
| **FHE Scheme Switching: CKKS Packed Linear Algebra to TFHE Non-Linear LUT** | PhD Year 4 | 2 SVG | [`Reports/pqc-fhe-scheme-switching-ckks-tfhe/`](Reports/pqc-fhe-scheme-switching-ckks-tfhe/README.md) |
| **FROST Threshold Schnorr Signatures & Pedersen Distributed Key Generation** | PhD Year 4 | 2 SVG | [`Reports/pqc-threshold-signatures-frost-dkg/`](Reports/pqc-threshold-signatures-frost-dkg/README.md) |
| **Fault-Tolerant Quantum Computing: Bravyi-Kitaev 15-to-1 Magic State Distillation** | PhD Year 4 | 2 SVG | [`Reports/quantum-fault-tolerant-magic-state-distillation/`](Reports/quantum-fault-tolerant-magic-state-distillation/README.md) |
| **Disaggregated Far-Memory Paging & Adaptive Majority-Stride Prefetching** | PhD Year 4 | 2 SVG | [`Reports/systems-disaggregated-memory-far-paging/`](Reports/systems-disaggregated-memory-far-paging/README.md) |
| **Linux `sched_ext` (eBPF Extensible Scheduler): Tail Latency & Workload-Aware Dispatch** | PhD Year 4 | 2 SVG | [`Reports/systems-ebpf-sched-ext-workload-tail/`](Reports/systems-ebpf-sched-ext-workload-tail/README.md) |
| **Verifiable Micro-Hypervisor: Stage-2 EPT Isolation & Inter-VM Communication (IVC)** | PhD Year 4 | 2 SVG | [`Reports/systems-verifiable-hypervisor-ept-ivc/`](Reports/systems-verifiable-hypervisor-ept-ivc/README.md) |
| **Binary Devirtualization & Mixed Boolean-Arithmetic (MBA) Deobfuscation** | PhD Year 4 | 2 SVG | [`Reports/verification-binary-devirtualization-mba-z3/`](Reports/verification-binary-devirtualization-mba-z3/README.md) |
| **Concolic Execution & Path-Explosion Mitigation (DFS vs. Generational SAGE Search)** | PhD Year 4 | 2 SVG | [`Reports/verification-concolic-colic-path-explosion/`](Reports/verification-concolic-colic-path-explosion/README.md) |
| **Hardware RTL Formal Equivalence Checking via AIG Miter & DPLL SAT** | PhD Year 4 | 2 SVG | [`Reports/verification-hardware-rtl-equivalence-aig/`](Reports/verification-hardware-rtl-equivalence-aig/README.md) |
| **Minimal Dependent Type Theory Kernel Checker (Calculus of Constructions)** | PhD Year 4 | 2 SVG | [`Reports/verification-lean-dependent-kernel-checker/`](Reports/verification-lean-dependent-kernel-checker/README.md) |
| **Circle STARKs over Mersenne-31 ($p = 2^{31} - 1$): Circle Group & Circle FFT** | PhD Year 4 | 2 SVG | [`Reports/zk-circle-stark-mersenne31-fft/`](Reports/zk-circle-stark-mersenne31-fft/README.md) |
| **GKR Protocol: Layered Arithmetic Circuits & Interactive Sumcheck** | PhD Year 4 | 2 SVG | [`Reports/zk-gkr-layered-circuit-sumcheck/`](Reports/zk-gkr-layered-circuit-sumcheck/README.md) |
| **Groth16 zk-SNARK: R1CS, QAP & Bilinear Pairing Verification** | PhD Year 4 | 2 SVG | [`Reports/zk-groth16-qap-bilinear-pairing/`](Reports/zk-groth16-qap-bilinear-pairing/README.md) |
| **WHIR: Reed-Solomon Proximity Testing with Sumcheck Folding** | PhD Year 4 | 2 SVG | [`Reports/zk-whir-reed-solomon-proximity/`](Reports/zk-whir-reed-solomon-proximity/README.md) |

</details>

<details>
<summary><strong>PhD Year 5 (20)</strong></summary>

| Report | Level | Charts | Path |
| :--- | :--- | ---: | :--- |
| **Cross-Shard Atomic Commit: 2PC vs. Compensating Sagas vs. TCC** | PhD Year 5 | 2 SVG | [`Reports/distributed-cross-shard-atomic-commit-sagas/`](Reports/distributed-cross-shard-atomic-commit-sagas/README.md) |
| **MEV-Resistant Threshold-Encrypted Mempool (Shamir DKG & Blind Ordering)** | PhD Year 5 | 2 SVG | [`Reports/distributed-mev-encrypted-mempool-threshold/`](Reports/distributed-mev-encrypted-mempool-threshold/README.md) |
| **Distributed Mixture-of-Experts (MoE): Expert Parallelism & All-to-All Routing** | PhD Year 5 | 2 SVG | [`Reports/ml-systems-distributed-moe-expert-parallelism/`](Reports/ml-systems-distributed-moe-expert-parallelism/README.md) |
| **Microscaling (MX) FP4 & FP6 Block-Floating-Point Quantization** | PhD Year 5 | 2 SVG | [`Reports/ml-systems-fp4-microscaling-mx-quantization/`](Reports/ml-systems-fp4-microscaling-mx-quantization/README.md) |
| **Neural Scaling Laws: Chinchilla Compute-Optimal Frontier & IsoFLOP Analysis** | PhD Year 5 | 2 SVG | [`Reports/ml-theory-scaling-laws-chinchilla-compute/`](Reports/ml-theory-scaling-laws-chinchilla-compute/README.md) |
| **CKKS FHE Bootstrapping: CoeffsToSlots, ModRaise & Chebyshev Sine Eval** | PhD Year 5 | 2 SVG | [`Reports/pqc-fhe-ckks-bootstrapping-sine-eval/`](Reports/pqc-fhe-ckks-bootstrapping-sine-eval/README.md) |
| **Multi-Key FHE (MK-RLWE) & Threshold Decryption with Smudging Noise** | PhD Year 5 | 2 SVG | [`Reports/pqc-multi-key-fhe-threshold-decryption/`](Reports/pqc-multi-key-fhe-threshold-decryption/README.md) |
| **Verifiable FHE (vFHE): Ring-to-Field ZK-SNARK Bridge** | PhD Year 5 | 2 SVG | [`Reports/pqc-verifiable-fhe-zk-snark-bridge/`](Reports/pqc-verifiable-fhe-zk-snark-bridge/README.md) |
| **Quantum LDPC Bivariate Bicycle (BB) CSS Codes over $\mathbb{F}_2$** | PhD Year 5 | 2 SVG | [`Reports/quantum-qldpc-bivariate-bicycle-codes/`](Reports/quantum-qldpc-bivariate-bicycle-codes/README.md) |
| **Confidential Computing: Intel TDX & AMD SEV-SNP Remote Attestation** | PhD Year 5 | 2 SVG | [`Reports/systems-confidential-computing-tdx-sev-attest/`](Reports/systems-confidential-computing-tdx-sev-attest/README.md) |
| **Formal Filesystem Crash Refinement: Crash-Hoare Verification & WAL Recovery** | PhD Year 5 | 2 SVG | [`Reports/systems-formal-filesystem-crash-refinement/`](Reports/systems-formal-filesystem-crash-refinement/README.md) |
| **Kernel-Bypass CXL 3.0 Pooled Memory Allocator & Hot-Page Tiering** | PhD Year 5 | 2 SVG | [`Reports/systems-kernel-bypass-cxl-pooled-allocator/`](Reports/systems-kernel-bypass-cxl-pooled-allocator/README.md) |
| **Neural Network Verification: CROWN, IBP & Linear Relaxation Bounds** | PhD Year 5 | 2 SVG | [`Reports/verification-neural-network-crown-ibp-bounds/`](Reports/verification-neural-network-crown-ibp-bounds/README.md) |
| **Probabilistic Programming: Variational Inference, ELBO & Variance Reduction** | PhD Year 5 | 2 SVG | [`Reports/verification-probabilistic-programming-vi-elbo/`](Reports/verification-probabilistic-programming-vi-elbo/README.md) |
| **Proof-Carrying Code (PCC): VCGen, Proof Certificates & Tiny Trusted Checker** | PhD Year 5 | 2 SVG | [`Reports/verification-proof-carrying-code-certificates/`](Reports/verification-proof-carrying-code-certificates/README.md) |
| **Smart Contract Verification: Symbolic Execution for Reentrancy Detection** | PhD Year 5 | 2 SVG | [`Reports/verification-smart-contract-reentrancy-symbolic/`](Reports/verification-smart-contract-reentrancy-symbolic/README.md) |
| **Binius: Binary Tower Fields & Small-Field Multilinear Packing** | PhD Year 5 | 2 SVG | [`Reports/zk-binius-binary-tower-fields/`](Reports/zk-binius-binary-tower-fields/README.md) |
| **LatticeFold: Post-Quantum Lattice-Based Folding & IVC** | PhD Year 5 | 2 SVG | [`Reports/zk-latticefold-post-quantum-ivc/`](Reports/zk-latticefold-post-quantum-ivc/README.md) |
| **MPC-in-the-Head (IKOS), Ligero & VOLE-in-the-Head** | PhD Year 5 | 2 SVG | [`Reports/zk-mpc-in-the-head-ligero-voole/`](Reports/zk-mpc-in-the-head-ligero-voole/README.md) |
| **zkVM Continuations & Offline Read/Write Memory Checking** | PhD Year 5 | 2 SVG | [`Reports/zk-zkvm-continuations-memory-checking/`](Reports/zk-zkvm-continuations-memory-checking/README.md) |

</details>

---

## 2. Systems, Security & Engineering CLI Tools (21 Tools)

| Project | Description | Test Command |
| :--- | :--- | :--- |
| **`api-mock-server`** | HTTP mock server driven by JSON route files: path parameters, any method, delays and simulated failures (`v0.1.1`) | `cd api-mock-server && python3 -W error -m unittest discover tests` |
| **`bloom-filter-cli`** | Persistent counting Bloom filter with SHA-256 double hashing, merging, and checksummed binary format (`v0.2.1`) | `cd bloom-filter-cli && python3 -W error -m unittest discover tests` |
| **`cert-expiry-sentinel`** | TLS certificate expiry monitor with pure-Python DER parser and RSA/ECDSA chain verification (`v0.2.1`) | `cd cert-expiry-sentinel && python3 -W error -m unittest discover tests` |
| **`cron-syntax-explainer`** | Cron expression explainer and next-run predictor with special strings and strict validation (`v0.2.1`) | `cd cron-syntax-explainer && python3 -W error -m unittest discover tests` |
| **`csv-sql-query`** | SQL over CSV and TSV files in an in-memory SQLite database, with type inference and index suggestions (`v0.1.1`) | `cd csv-sql-query && python3 -W error -m unittest discover tests` |
| **`dns-propagation-tracker`** | DNS propagation checker that asks several public resolvers at once (`v0.1.1`) | `cd dns-propagation-tracker && python3 -W error -m unittest discover tests` |
| **`entropy-leak-detector`** | Secret scanner for source code based on Shannon entropy and letter-pair statistics (`v0.1.1`) | `cd entropy-leak-detector && python3 -W error -m unittest discover tests` |
| **`env-drift-checker`** | Drift detector that compares `.env` files with their templates (`v0.1.1`) | `cd env-drift-checker && python3 -W error -m unittest discover tests` |
| **`git-squash-helper`** | Writes one conventional commit message from the messages of a branch (`v0.1.1`) | `cd git-squash-helper && python3 -W error -m unittest discover tests` |
| **`ip-cidr-trie`** | IPv4/IPv6 longest-prefix-match radix tree with route aggregation (`v0.1.1`) | `cd ip-cidr-trie && python3 -W error -m unittest discover tests` |
| **`json-schema-infer`** | JSON Schema inference from sample data with recursive type unification (`v0.1.1`) | `cd json-schema-infer && python3 -W error -m unittest discover tests` |
| **`jwt-audit-toolkit`** | Offline JWT auditor for weak algorithms, missing signatures, guessable secrets and bad dates (`v0.1.1`) | `cd jwt-audit-toolkit && python3 -W error -m unittest discover tests` |
| **`log-anomaly-detector`** | Log anomaly detector using z-scores over earlier time windows (`v0.1.1`) | `cd log-anomaly-detector && python3 -W error -m unittest discover tests` |
| **`markdown-link-auditor`** | Markdown auditor for broken local links and anchors; it requests no web addresses (`v0.1.1`) | `cd markdown-link-auditor && python3 -W error -m unittest discover tests` |
| **`math-video-engine`** | Programmatic mathematical animation engine for calculus, Fourier, and Goldbach (`v0.1.1`) | `cd math-video-engine && pytest -q` |
| **`pcap-flow-summarizer`** | Packet capture (PCAP) flow summary with TCP state tracking and packet gap statistics (`v0.1.1`) | `cd pcap-flow-summarizer && python3 -W error -m unittest discover tests` |
| **`pra-containment`** | Probabilistic risk assessment (PRA) model with Copula dependency modeling (`v0.1.1`) | `cd pra-containment && python3 -W error -m unittest discover tests` |
| **`regex-bench-fuzzer`** | ReDoS fuzzer that times regular expressions on attack strings built from the pattern itself (`v0.1.1`) | `cd regex-bench-fuzzer && python3 -W error -m unittest discover tests` |
| **`sandbox-audit-guard`** | Pattern-based scanner for dangerous shell commands, with a Merkle tree over the command log (`v0.1.1`) | `cd sandbox-audit-guard && python3 -W error -m unittest discover tests` |
| **`sqlite-vault-kv`** | Encrypted key-value store in SQLite: SHA-256 counter-mode stream cipher, HMAC-SHA256 and PBKDF2 (`v0.1.1`) | `cd sqlite-vault-kv && python3 -W error -m unittest discover tests` |
| **`sys-metric-daemon`** | System metrics exporter in Prometheus format with streaming statistics (`v0.1.1`) | `cd sys-metric-daemon && python3 -W error -m unittest discover tests` |

---

## 3. Undergraduate CS Foundations Archive (Years 1–2)

- **Algorithms & Data Structures (`AlgAndDS/`, `ACSL/`):** C/C++ BST, Segment Trees, Dijkstra, MST, Topological Sort, DP (Matrix Chain, Rod Cutting, Assembly Line), Huffman coding, Fast Inverse Square Root. Thirteen of the solutions are compared with brute force: `python3 -W error -m unittest discover -s AlgAndDS -p 'test_*.py'` (needs a C++ compiler).
- **Systems & Languages (`rustStudy/`, `goStudy/`, `Python/`, `Java/`, `KopringBootAws/`, `Flutter/`):** Rust ownership/borrowing, Go fundamentals, Kotlin/Spring Boot/AWS backend services, Java OOP.
- **Web & Blockchain (`Web/`, `BLCN/`):** HTML/CSS/JS, TypeScript, React, Vue, Node.js/Express, Django, basic proof-of-work blockchain prototypes.
- **Machine Learning (`DeepLearning/`):** Introductory neural network notebooks and LSTM loss experiments.

See [CHANGELOG.md](CHANGELOG.md) for full release history.
