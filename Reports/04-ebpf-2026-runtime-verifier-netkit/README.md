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
  - `MiniBpfVerifier`: Tracks `PTR_TO_CTX` / `PTR_TO_MEM` / `SCALAR` register state and causal provenance, emitting structured diagnostics on kfunc contract violations (`bpf_cpumask_populate`).
  - `simulate_cve_mitigation()`: Quantifies exploit blocking vs. benign availability for Killswitch vs. eBPF live-patch.
  - `bench_veth_vs_netkit()`: Benchmarks backlog-queued packet handoff vs. direct zero-copy peer dispatch.
  - `BpfToken` capability checker & `bench_bpf_arena_zerocopy()` shared-page vs. copy benchmark.
- [`test_poc.py`](test_poc.py): Validates verifier rejection/acceptance, causal path diagnostics, BPF Token enforcement, and datapath/arena speedups.

```bash
python3 Reports/04-ebpf-2026-runtime-verifier-netkit/poc.py
python3 -W error -m unittest discover -s Reports/04-ebpf-2026-runtime-verifier-netkit -v
```

---

## 3. Benchmark Results & Visual Analysis

| Subsystem | Baseline | Modern eBPF Mechanism | Measured Result |
| :--- | :--- | :--- | :--- |
| CVE Mitigation (Benign Availability) | Killswitch: `0.0%` | eBPF Live-Patch: **`100.0%`** | 100% exploit block without outage |
| Container Packet Pipeline | `veth`: `15,709.9 Kpps` (`0.064 µs/pkt`) | `netkit`: **`59,649.6 Kpps`** (`0.017 µs/pkt`) | **3.8x higher local pipeline rate** |
| Shared Data Transfer (400 x 256 KB) | Map Copy: `1.503 ms` | `bpf_arena`: **`0.013 ms`** | **116.7x speedup** |

![Killswitch vs eBPF Live-Patch](charts/killswitch_vs_ebpf_livepatch.svg)

![veth vs netkit Throughput](charts/veth_vs_netkit_throughput.svg)

![bpf_arena Zero-Copy](charts/bpf_arena_zerocopy.svg)
