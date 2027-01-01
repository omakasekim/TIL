# Networking: DPDK Poll Mode Driver (PMD) vs. Kernel Interrupt Stack

> **Level:** Master's Year 2

## 1. Technical Overview

At 10 GbE minimum-sized (64-byte) line rate (**14.88 million packets per second**), a 3.0 GHz CPU core has a budget of only **201.6 CPU cycles per packet**. The standard Linux kernel interrupt-driven networking path spends ~2,150 cycles/packet on hardware IRQs, context switches, `sk_buff` allocation/deallocation, and general-purpose protocol processing—saturating a single core at just **1.40 Mpps** and dropping over 90% of incoming traffic at line rate.

**DPDK (Data Plane Development Kit)** achieves multi-tens-of-Mpps per-core forwarding via three architectural shifts:
1. **Poll Mode Driver (PMD):** Dedicates pinned cores to continuously poll NIC RX/TX descriptor rings in user space with **zero hardware interrupts**.
2. **Lock-Free Ring Buffers (`rte_ring`) & Hugepage Mempools:** Pre-allocates fixed `mbuf` pools on 2 MiB/1 GiB hugepages to eliminate dynamic allocation and TLB misses.
3. **Batched Burst Processing (`rx_burst`):** Processes up to 32 packets per poll, amortizing PCIe MMIO descriptor updates and keeping forwarding code hot in L1 instruction cache.

```mermaid
flowchart LR
    NIC["NIC RX Ring"] -->|"DMA to Hugepage mbufs"| PMD["User-Space DPDK PMD (0 IRQs)"]
    PMD -->|"rx_burst(B=32)"| Ring["Lock-Free rte_ring (SPSC)"]
    Ring -->|"~68.8 cycles/pkt"| TX["NIC TX Burst (> 14.88 Mpps Line Rate)"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements a power-of-two lock-free SPSC ring buffer (`RteRing`) with burst enqueue/dequeue and a 3.0 GHz single-core forwarding cycle-budget model comparing Kernel IRQ/NAPI against DPDK PMD across offered loads (`1–20 Mpps`) and burst sizes (`B = 1..32`).
- [`test_poc.py`](test_poc.py): Verifies `RteRing` FIFO ordering and capacity bounds, and confirms DPDK PMD sustains 10 GbE line rate (`14.88 Mpps`, 0% drops) while Kernel IRQ drops `> 85%` of packets.

```bash
uv run --python 3.12 python -W error Reports/networking-dpdk-poll-mode-driver/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/networking-dpdk-poll-mode-driver -v
```

---

## 3. Model Results & Visual Analysis

These figures come from a cost model, not from a network card: the kernel path is assumed to cost 2,150 cycles per packet, and the DPDK path 65 cycles per packet plus 120 cycles per burst. Throughput is the clock rate divided by that cost.

### Single-Core Forwarding Throughput (3.0 GHz Core, 64B Packets)

| Offered Load (Mpps) | Kernel IRQ Delivered (Mpps) | Kernel Drop Rate | DPDK `B=1` (Mpps) | DPDK `B=32` (Mpps) | DPDK `B=32` Drop Rate |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `1.00` | 1.00 | 0.00% | 1.00 | **1.00** | **0.00%** |
| `2.00` | 1.40 | 30.23% | 2.00 | **2.00** | **0.00%** |
| `5.00` | 1.40 | 72.09% | 5.00 | **5.00** | **0.00%** |
| `10.00` | 1.40 | 86.05% | 10.00 | **10.00** | **0.00%** |
| `14.88` (10GbE Line) | 1.40 | 90.62% | 14.88 | **14.88** | **0.00%** |
| `20.00` | 1.40 | 93.02% | 16.22 | **20.00** | **0.00%** |

### Burst-Size Amortization (`cycles/packet`)

| Configuration | `DPDK B=1` | `DPDK B=4` | `DPDK B=8` | `DPDK B=16` | `DPDK B=32` | `Kernel IRQ` |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **CPU Cycles / Packet** | 185.0 | 95.0 | 80.0 | 72.5 | **68.8** | 2,150.0 |

![DPDK vs Kernel Throughput](charts/dpdk_vs_kernel_throughput.svg)

![DPDK Cycles per Packet](charts/dpdk_cycles_per_packet.svg)
