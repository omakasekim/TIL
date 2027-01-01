# Networking: RDMA / RoCEv2 Zero-Copy Kernel Bypass vs. Kernel TCP/IP

> **Level:** Master's Year 2

## 1. Technical Overview

Traditional kernel TCP/IP networking incurs steep per-message CPU and latency overhead at 100 Gbps+ link speeds: every `send()`/`recv()` crosses the user/kernel syscall boundary, allocates `sk_buff` descriptors, copies payloads between user buffers and kernel socket buffers, runs the TCP/IP state machine, and wakes the remote CPU via hardware interrupts and `softirq` processing.

**RDMA over Converged Ethernet (RoCEv2)** offloads transport framing and DMA directly to the RDMA NIC (RNIC) via **kernel bypass**:
1. **Registered Memory Regions (`lkey` / `rkey`):** Applications pin user-space buffers and register virtual-to-physical mappings with the RNIC protection domain.
2. **Queue Pairs (SQ / RQ / CQ):** Work requests are posted directly from user space via MMIO doorbell writes and polled from a Completion Queue (CQ) with zero syscalls.
3. **One-Sided Verbs (`RDMA_WRITE` / `RDMA_READ`):** The initiator's RNIC DMAs payloads directly into or out of the remote host's memory with **0 remote CPU interrupts** and **0 data copies**.

```mermaid
flowchart LR
    App["User-Space App"] -->|"MMIO Doorbell (0 syscalls)"| RNIC1["Local RNIC (RoCEv2)"]
    RNIC1 -->|"Zero-Copy PCIe DMA + 100GbE"| RNIC2["Remote RNIC"]
    RNIC2 -->|"rkey Check + Direct DMA (0 Remote CPU)"| MR["Remote Registered MemoryRegion"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements an RDMA protection-domain & MemoryRegion simulator (`RDMAClusterNode`) supporting `rdma_write` and `rdma_read` with `rkey`/bounds enforcement and zero remote CPU interrupts, and two-sided `post_send` / `post_recv`, which cost the remote CPU one interrupt per message, paired with a 100 Gbps latency and CPU-cycle model comparing RoCEv2 RDMA against Kernel TCP/IP across 64 B to 64 KiB payloads.
- [`test_poc.py`](test_poc.py): Verifies one-sided RDMA write/read roundtrips with zero remote interrupts, protection-domain rejection of invalid `rkey` and out-of-bounds offsets, and strict latency/CPU advantages over TCP.

```bash
uv run --python 3.12 python -W error Reports/networking-rdma-roce-zero-copy/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/networking-rdma-roce-zero-copy -v
```

---

## 3. Benchmark Results & Visual Analysis

Functional verification confirmed `roundtrip_matched = True`, `remote_cpu_interrupts = 0`, and `cq_completions = 2` for one write and one read. A two-sided send of the same message raises `1` remote interrupt.

The table is the output of the cost model in `model_transfer_metrics`, which uses assumed typical costs. It is not a measurement on RDMA hardware.

| Payload Size | Kernel TCP Latency ($\mu$s) | RoCEv2 RDMA Latency ($\mu$s) | Latency Speedup | Kernel TCP CPU Cycles | RoCEv2 RDMA CPU Cycles | CPU Reduction |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `64 B` | 12.31 | **1.91** | **6.46×** | 14,028.8 | **180.0** | **77.9×** |
| `512 B` | 12.39 | **1.96** | **6.34×** | 14,230.4 | **180.0** | **79.1×** |
| `4 KiB` | 13.03 | **2.34** | **5.57×** | 15,843.2 | **180.0** | **88.0×** |
| `16 KiB` | 15.21 | **3.66** | **4.16×** | 21,372.8 | **180.0** | **118.7×** |
| `64 KiB` | 23.94 | **8.94** | **2.68×** | 43,491.2 | **180.0** | **241.6×** |

![RDMA vs TCP Latency](charts/rdma_vs_tcp_latency.svg)

![RDMA vs TCP CPU Cycles](charts/rdma_cpu_overhead.svg)
