# eBPF Systems Architecture: Verifier Diagnostics, Runtime Live-Patching, `netkit` & `bpf_arena`

> **Level:** PhD Year 1 / Kernel Programmability & Security Research

## 1. Technical Overview

eBPF bridges the kernel/user-space paradox—combining kernel-level visibility and native JIT speed with user-space programmability—under static Verifier safety (`RFC 9669` BPF ISA, `CO-RE` + `BTF` cross-kernel portability).

### Core Architectural Pillars
1. **Runtime CVE Mitigation (eBPF Live-Patching vs. Killswitch):** Short-circuiting a vulnerable kernel function via a global killswitch (`/sys/kernel/security/killswitch/control`) disrupts benign callers. eBPF hooks inspect call arguments in-flight, dropping only exploit payloads with zero downtime or reboot.
2. **Structured Verifier Diagnostics:** Replaces multi-megabyte raw register-state dumps with causal diagnostics (`Reason`, `AT`, `Causal path`, `Suggestion`) to eliminate the slow VM-boot/veristat debugging loop.
3. **Container Datapath (`netkit` vs. `veth`):** Eliminates `veth`'s per-CPU backlog queue and softirq handoff, bringing Pod-to-Pod latency and single-flow TCP throughput up to bare-host parity.
4. **Upstream Security & Memory Primitives:**
   - **BPF Tokens:** Fine-grained delegation of `CAP_BPF` scoped by command, program type, and map type.
   - **Program Signing:** Restricts kernel execution to cryptographically signed BPF programs.
   - **`bpf_arena`:** Zero-copy shared memory pages mapped concurrently into user space and eBPF programs.

```mermaid
flowchart LR
    subgraph veth["Legacy veth Path"]
        P1["Pod"] --> V1["veth_tx"] --> Q["Per-CPU Backlog Queue + skb copy"] --> S["SoftIRQ"] --> E1["eth0"]
    end
    subgraph netkit["netkit Direct Path"]
        P2["Pod"] --> NK["netkit BPF Peer Redirect"] --> E2["eth0"]
    end
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py):
  - `MiniBpfVerifier`: Tracks `PTR_TO_CTX` / `PTR_TO_MEM` / `SCALAR` register state and causal provenance, emitting structured diagnostics on kfunc contract violations (`bpf_cpumask_populate`). It also rejects reads of unset registers (including `r1`–`r5` after a call, and `r0` at exit), pointer arithmetic, and unknown instructions or kfuncs.
  - `simulate_cve_mitigation()`: Sends one stream of good and oversized requests to a toy vulnerable function behind a Killswitch and behind an eBPF live-patch, and counts what gets through.
  - `bench_veth_vs_netkit()`: Times a Python stand-in: packet copy and backlog queue vs. direct peer dispatch without a copy.
  - `BpfToken` capability checker & `bench_bpf_arena_zerocopy()` shared-page vs. copy benchmark.
- [`test_poc.py`](test_poc.py): Validates verifier rejection/acceptance, causal path diagnostics, BPF Token enforcement, and datapath/arena speedups.

```bash
python3 Reports/04-ebpf-2026-runtime-verifier-netkit/poc.py
python3 -W error -m unittest discover -s Reports/04-ebpf-2026-runtime-verifier-netkit -v
```

---

## 3. Benchmark Results & Visual Analysis

| Subsystem | Baseline | Modern eBPF Mechanism | Result |
| :--- | :--- | :--- | :--- |
| CVE Mitigation (Benign Availability) | Killswitch: `0.0%` | eBPF Live-Patch: **`100.0%`** | 100% exploit block without outage |
| Container Packet Pipeline | `veth`: `5,035.3 Kpps` (`0.199 µs/pkt`) | `netkit`: **`17,574.2 Kpps`** (`0.057 µs/pkt`) | **3.5x higher local pipeline rate** |
| Shared Data Transfer (400 x 256 KB) | Map Copy: `2.859 ms` | `bpf_arena`: **`0.034 ms`** | **84.1x speedup** |

The last two rows time Python stand-ins (a packet copy plus a queue, and a buffer copy) in one process. They show what removing the copy saves, not the speed of a real `veth`, `netkit` or `bpf_arena`, and they vary from run to run. The mitigation row is exact: 200 exploit and 9,800 benign requests go through both hooks.

![Killswitch vs eBPF Live-Patch](charts/killswitch_vs_ebpf_livepatch.svg)

![veth vs netkit Throughput](charts/veth_vs_netkit_throughput.svg)

![bpf_arena Zero-Copy](charts/bpf_arena_zerocopy.svg)
