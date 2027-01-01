# Unikernel vs. MicroVM vs. Container: Boot Latency, Density & Isolation

> **Level:** PhD Year 3

## 1. Technical Overview

Multi-tenant serverless and cloud-native workloads face a fundamental three-way tradeoff between **cold-start boot latency**, **memory density**, and **security isolation**:

- **Traditional VM (QEMU/KVM):** Strong hardware virtualization (VT-x/EPT), but legacy BIOS/UEFI + full Linux + systemd incurs `~2.1s` cold-start latency and `272 MiB` RAM/instance.
- **MicroVM (Firecracker):** Strips legacy device emulation and boots a minimal Linux kernel directly, cutting cold start to `~141 ms` and RAM to `40 MiB` while keeping VT-x hardware isolation.
- **Container (`runc`):** Shares the host Linux kernel (fast `~53.5 ms` start and `24 MiB` RAM), but exposes `~310` host kernel syscalls across a weaker software isolation boundary.
- **Unikernel (LibOS):** Compiles the application directly with minimal OS libraries into a single-address-space VM image, eliminating userspace init and syscall boundaries (`~14.1 ms` cold start, `20 MiB` RAM, `819` instances per 16 GiB host, and full VT-x hardware isolation).

```mermaid
flowchart LR
    VM["Traditional VM: 2116ms | 60/16GB | VT-x"] --> MVM["MicroVM: 141ms | 409/16GB | VT-x"]
    CTR["Container: 53.5ms | 682/16GB | Shared Kernel"] --> UNI["Unikernel: 14.1ms | 819/16GB | VT-x + 0 Syscalls"]
    MVM --> UNI
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/systems-unikernel-vs-microvm-boot-isolation/poc.py
python3 -W error -m unittest discover -s Reports/systems-unikernel-vs-microvm-boot-isolation -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Cold-Start Latency, Memory Density (16 GiB Host) & Isolation (200 Serverless Burst Invocations)

These are not measurements. Each runtime has assumed boot-stage times and memory sizes in `poc.py`; p50 and p99 come from 200 draws with 6% random jitter around the sum of its stages. The isolation score is 50 points for a hardware boundary (15 without one) plus up to 50 for fewer syscalls. For the two VM types the syscalls belong to the guest's own kernel, for the container to the host kernel.

| Runtime Architecture | p50 Boot (ms) | p99 Boot (ms) | Mem / Instance (MiB) | Max Instances (16 GiB) | Exposed Syscalls | HW Isolation | Isolation Score |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- | ---: |
| `Traditional VM` | `2,116.11` | `2,386.80` | `272.0` | 60 | 350 | `True` | `50.0` |
| `MicroVM (Firecracker)` | `141.41` | `159.50` | `40.0` | 409 | 350 | `True` | `50.0` |
| `Container (runc)` | `53.53` | `60.38` | `24.0` | 682 | 310 | `False` | `20.7` |
| `Unikernel (LibOS)` | **`14.14`** | **`15.95`** | **`20.0`** | **819** | **0** | **`True`** | **`100.0`** |

![Boot Latency Comparison](charts/boot_latency_comparison.svg)

![Density vs Isolation](charts/density_vs_isolation.svg)
