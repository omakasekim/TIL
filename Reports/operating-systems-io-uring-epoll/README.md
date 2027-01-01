# Operating Systems: `io_uring` vs. `epoll` vs. Blocking Thread I/O

> **Level:** Undergraduate Year 4 (Computer Science)

## 1. Technical Overview

High-IOPS NVMe storage and 100GbE networking expose the overhead of per-operation POSIX syscalls (especially under Meltdown/Spectre KPTI mitigations). This module models and compares four Linux I/O architectures:

1. **Blocking Thread-per-Connection:** Every I/O operation pays a syscall boundary crossing plus kernel thread scheduling/context-switch overhead.
2. **`epoll` (Readiness-Based Multiplexing):** Eliminates thread context switches via a single event loop, but still requires `1` `epoll_wait` per batch plus `B` individual `read`/`write` syscalls (`1 + 1/B` syscalls/op).
3. **`io_uring` (Completion-Based Ring Buffers):** Shares lockless Submission Queue (SQ) and Completion Queue (CQ) ring buffers in `mmap`ed memory between userspace and the kernel, submitting `B` requests with a single `io_uring_enter` syscall (`1/B` syscalls/op).
4. **`io_uring + SQPOLL`:** A dedicated kernel polling thread consumes SQEs continuously, achieving **zero syscalls per I/O** on the hot path.

```mermaid
flowchart LR
    App["Userspace App"] -->|"Write B SQEs (no syscall)"| SQ["Shared SQ Ring (mmap)"]
    SQ -->|"1x io_uring_enter (or SQPOLL)"| Kern["Linux Kernel I/O Workers"]
    Kern -->|"Post B CQEs"| CQ["Shared CQ Ring (mmap)"]
    CQ -->|"Lockless Head Advance"| App
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements a power-of-two `IoUringRing` with wrap-around masking, SQ backpressure, kernel completion posting, CQ backpressure, and CQE reaping, alongside a cost model sweeping batch sizes $B \in \{1, 4, 16, 32, 64, 128\}$ over 4,096 4 KB I/O operations.
- [`test_poc.py`](test_poc.py): Verifies SQ/CQ ring wrap-around, full-ring backpressure, completions that survive a full CQ, and strict throughput ordering (`SQPOLL > io_uring > epoll > blocking`).

```bash
uv run --python 3.12 python -W error Reports/operating-systems-io-uring-epoll/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/operating-systems-io-uring-epoll -v
```

---

## 3. Model Results & Visual Analysis

These figures come from the cost model in `simulate_io_model` (assumed: 0.65 µs per syscall, 2.40 µs per context switch, 0.04 µs per ring operation, 0.35 µs of device time per operation). They are not measurements of a Linux kernel.

### 3.1 Baseline Comparison (4,096 Ops, Batch Size $B = 32$)

| I/O Architecture | Total Syscalls | Syscalls / Op | Throughput (KIOPS) | p99 Completion Latency ($\mu$s) |
| :--- | ---: | ---: | ---: | ---: |
| Blocking Threads | 4,096 | 1.0000 | 294.1 | **3.40** |
| `epoll` | 4,224 | 1.0312 | 908.8 | 35.21 |
| `io_uring` (Batched) | 128 | 0.0312 | **2,220.7** | 14.41 |
| **`io_uring` + SQPOLL** | **0** | **0.0000** | **2,317.2** | 13.81 |

At $B = 32$, `io_uring` reduces syscall crossings by **33×** vs. `epoll` and increases throughput by **2.44×** (908.8 → 2,220.7 KIOPS). Batching has a price: the last operation of a batch waits for the whole batch, so p99 completion latency at $B = 32$ is higher than for one blocking call in this model. `io_uring` still cuts it by **2.44×** vs. `epoll`.

![I/O Throughput Comparison](charts/io_throughput_comparison.svg)

![Batch Scaling KIOPS](charts/batch_scaling_kiops.svg)
