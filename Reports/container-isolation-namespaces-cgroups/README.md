# Container Isolation: Linux Namespaces, cgroups v2 & seccomp-BPF

> **Level:** Undergraduate Year 4 (Computer Science)

## 1. Technical Overview

Linux containers (Docker, containerd, Kubernetes pods) are not virtual machines; they are standard processes confined by three orthogonal kernel primitives:

1. **Namespaces (Visibility Isolation):** `PID` namespaces remap container init to PID 1 and block cross-container signaling; `Mount` namespaces (`pivot_root`) confine filesystem resolution to the container's `rootfs`; `Network` namespaces isolate virtual Ethernet (`veth`) interfaces.
2. **cgroups v2 (Resource Control):** Enforces hierarchical CPU quotas (`cpu.max` CFS bandwidth throttling) to neutralize noisy-neighbor contention, and two-tier memory limits (`memory.high` throttling before `memory.max` OOM-kill).
3. **seccomp-BPF (Attack-Surface Reduction):** Attaches a default-deny BPF syscall allowlist that returns `EPERM` on privileged kernel interfaces (`ptrace`, `mount`, `kexec_load`, `bpf`).

```mermaid
flowchart LR
    Proc["Container Process (ns_pid=1)"] --> NS["Namespaces\n(PID / Mount / Net Isolation)"]
    Proc --> CG["cgroups v2\n(cpu.max Quota + memory.high/max)"]
    Proc --> Sec["seccomp-BPF\n(Default-Deny Syscall Filter)"]
    NS --> Kern["Shared Linux Kernel"]
    CG --> Kern
    Sec --> Kern
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements `ContainerNamespace` (PID translation + path-traversal blocking), `CgroupV2` (CFS `cpu.max` bandwidth throttling + `memory.high`/`memory.max` OOM enforcement), and `SeccompBPFFilter`, simulating a latency-sensitive Web tenant (`45 ms` SLA) co-located with a `95 ms` noisy-neighbor Batch container.
- [`test_poc.py`](test_poc.py): Verifies PID/mount isolation, cgroups v2 CPU SLA protection and memory OOM progression, and seccomp-BPF syscall blocking.

```bash
uv run --python 3.12 python -W error Reports/container-isolation-namespaces-cgroups/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/container-isolation-namespaces-cgroups -v
```

---

## 3. Simulation Results & Visual Analysis

These numbers come from a small scheduling model, not from a running kernel: 20 periods of 100 ms on one CPU. The unconfined case splits the CPU in proportion to demand (45 : 95), which stands for a Batch tenant with about twice as many runnable threads. If each tenant had a single thread, a fair scheduler would already give Web its 45 ms.

| Isolation Mode | Web Avg CPU (ms / 100ms) | Batch Avg CPU (ms / 100ms) | Web SLA Attainment (45ms) | Batch Throttled Periods |
| :--- | ---: | ---: | ---: | ---: |
| Unconfined Host | 32.0 ms | 68.0 ms | 0.0% | 0 / 20 |
| **cgroups v2 (`cpu.max`)** | **45.0 ms** | **35.0 ms** | **100.0%** | 20 / 20 |

Additional verified isolation invariants:
- **Memory Controller Progression:** `100 MB -> OK`, `180 MB -> THROTTLED_HIGH`, `280 MB -> OOM_KILLED`.
- **seccomp-BPF Audit:** Blocked **4 / 4** dangerous syscalls (`ptrace`, `mount`, `kexec_load`, `bpf`) while permitting benign I/O syscalls (`read`, `write`, `epoll_wait`).

![cgroups v2 CPU Isolation](charts/cgroups_cpu_isolation.svg)

![Web Tenant SLA Attainment](charts/web_sla_attainment.svg)
