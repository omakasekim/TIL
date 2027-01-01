#!/usr/bin/env python3
"""Year 4 Module 06: Operating Systems — io_uring vs. epoll vs. Blocking I/O.

Implements:
1. Discrete-event kernel/userspace I/O subsystem model accounting for:
   - User/kernel boundary crossing (syscall entry/exit + KPTI/speculation overhead),
   - Thread context-switch overhead (blocking thread-per-connection),
   - epoll_wait readiness notification + per-fd read/write syscalls,
   - io_uring lockless shared-memory Submission Queue (SQ) & Completion Queue (CQ)
     ring buffers with batched io_uring_enter and SQPOLL (zero-syscall submit).
2. Functional SQ/CQ ring buffer implementation with head/tail wrap-around and
   completion harvesting.
3. Model results for syscalls/op, throughput (KIOPS), and p99 completion latency
   (time from the start of a batch until an operation completes) across batch
   sizes B in {1, 4, 16, 32, 64, 128}.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


@dataclass(frozen=True)
class SQE:
    req_id: int
    op: str  # "READ" or "WRITE"
    fd: int
    nbytes: int


@dataclass(frozen=True)
class CQE:
    req_id: int
    res: int  # bytes transferred or negative errno


class IoUringRing:
    """Power-of-two lockless SPSC Submission/Completion ring buffer model."""

    def __init__(self, depth: int = 256) -> None:
        assert depth > 0 and (depth & (depth - 1)) == 0, "depth must be power of two"
        self.mask = depth - 1
        self.depth = depth
        self.sq: List[Optional[SQE]] = [None] * depth
        self.cq: List[Optional[CQE]] = [None] * depth
        self.sq_head = 0
        self.sq_tail = 0
        self.cq_head = 0
        self.cq_tail = 0

    def sq_space(self) -> int:
        return self.depth - (self.sq_tail - self.sq_head)

    def submit_sqe(self, sqe: SQE) -> bool:
        if self.sq_space() == 0:
            return False
        self.sq[self.sq_tail & self.mask] = sqe
        self.sq_tail += 1
        return True

    def cq_space(self) -> int:
        return self.depth - (self.cq_tail - self.cq_head)

    def kernel_process_all(self) -> int:
        """Kernel consumes queued SQEs and posts CQEs until the SQ is empty or the CQ is full.

        SQEs left over stay queued, so completions that were not reaped are never overwritten.
        """
        processed = 0
        while self.sq_head < self.sq_tail and self.cq_space() > 0:
            sqe = self.sq[self.sq_head & self.mask]
            self.sq_head += 1
            assert sqe is not None
            self.cq[self.cq_tail & self.mask] = CQE(req_id=sqe.req_id, res=sqe.nbytes)
            self.cq_tail += 1
            processed += 1
        return processed

    def reap_cqe(self) -> Optional[CQE]:
        if self.cq_head == self.cq_tail:
            return None
        cqe = self.cq[self.cq_head & self.mask]
        self.cq_head += 1
        return cqe


def simulate_io_model(
    mode: str,
    total_ops: int = 4096,
    batch_size: int = 32,
) -> Dict[str, float]:
    """Simulate kernel/userspace cost for blocking, epoll, io_uring, and io_uring+SQPOLL."""
    # Microsecond cost parameters modeled after modern x86_64 Linux with KPTI
    syscall_us = 0.65
    ctx_switch_us = 2.40
    ring_op_us = 0.04
    nvme_device_us = 0.35  # amortized parallel NVMe completion time per op

    syscalls = 0
    total_cpu_us = 0.0
    per_op_latencies: List[float] = []

    if mode == "blocking_threads":
        for _ in range(total_ops):
            syscalls += 1
            op_us = syscall_us + ctx_switch_us + nvme_device_us
            total_cpu_us += op_us
            per_op_latencies.append(op_us)
    elif mode == "epoll":
        # 1 epoll_wait per batch + 1 read/write syscall per ready fd
        for start in range(0, total_ops, batch_size):
            n = min(batch_size, total_ops - start)
            syscalls += 1 + n
            op_us = syscall_us + nvme_device_us + 0.08
            total_cpu_us += syscall_us + n * op_us
            per_op_latencies.extend(syscall_us + (i + 1) * op_us for i in range(n))
    elif mode in ("io_uring", "io_uring_sqpoll"):
        ring = IoUringRing(depth=max(256, 1 << (batch_size - 1).bit_length()))
        reaped = 0
        for start in range(0, total_ops, batch_size):
            n = min(batch_size, total_ops - start)
            for i in range(n):
                ok = ring.submit_sqe(SQE(req_id=start + i, op="READ", fd=3, nbytes=4096))
                assert ok
            if mode == "io_uring":
                syscalls += 1  # single io_uring_enter submits entire batch
                submit_us = syscall_us
            else:
                submit_us = 0.05  # kernel SQPOLL thread polls ring without syscall
            done = ring.kernel_process_all()
            assert done == n
            for _ in range(n):
                cqe = ring.reap_cqe()
                assert cqe is not None and cqe.res == 4096
                reaped += 1
            # n SQEs are written first; completions then arrive one by one
            submit_done_us = submit_us + n * ring_op_us
            op_us = nvme_device_us + ring_op_us
            total_cpu_us += submit_done_us + n * op_us
            per_op_latencies.extend(submit_done_us + (i + 1) * op_us for i in range(n))
        assert reaped == total_ops
    else:
        raise ValueError(f"Unknown mode: {mode}")

    per_op_latencies.sort()
    p99_us = per_op_latencies[int(0.99 * (len(per_op_latencies) - 1))]
    kiops = (total_ops / (total_cpu_us / 1e6)) / 1000.0
    return {
        "mode": mode,
        "batch_size": float(batch_size),
        "syscalls": float(syscalls),
        "syscalls_per_op": round(syscalls / total_ops, 4),
        "kiops": round(kiops, 1),
        "p99_us": round(p99_us, 3),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    modes = ["blocking_threads", "epoll", "io_uring", "io_uring_sqpoll"]
    baseline = {m: simulate_io_model(m, total_ops=4096, batch_size=32) for m in modes}

    grouped_bar_chart(
        title="I/O Subsystem Throughput (KIOPS) at Batch Size 32",
        subtitle="io_uring amortizes syscall crossings via lockless SQ/CQ rings; SQPOLL eliminates submit syscalls",
        categories=["Blocking Threads", "epoll", "io_uring", "io_uring + SQPOLL"],
        series=[
            ("Throughput (KIOPS)", [baseline[m]["kiops"] for m in modes]),
        ],
        y_label="Throughput (KIOPS, higher is better)",
        out_path=out_dir / "io_throughput_comparison.svg",
    )

    batches = [1, 4, 16, 32, 64, 128]
    epoll_sc: List[float] = []
    uring_sc: List[float] = []
    epoll_kiops: List[float] = []
    uring_kiops: List[float] = []
    sqpoll_kiops: List[float] = []

    for b in batches:
        e = simulate_io_model("epoll", total_ops=4096, batch_size=b)
        u = simulate_io_model("io_uring", total_ops=4096, batch_size=b)
        s = simulate_io_model("io_uring_sqpoll", total_ops=4096, batch_size=b)
        epoll_sc.append(e["syscalls_per_op"])
        uring_sc.append(u["syscalls_per_op"])
        epoll_kiops.append(e["kiops"])
        uring_kiops.append(u["kiops"])
        sqpoll_kiops.append(s["kiops"])

    line_chart(
        title="Throughput Scaling Across Submission Batch Sizes",
        subtitle="epoll plateaus due to 1 read/write syscall per fd; io_uring approaches SQPOLL ceiling as B grows",
        x_labels=[f"B={b}" for b in batches],
        series=[
            ("epoll (KIOPS)", epoll_kiops),
            ("io_uring (KIOPS)", uring_kiops),
            ("io_uring SQPOLL (KIOPS)", sqpoll_kiops),
        ],
        y_label="Throughput (KIOPS)",
        out_path=out_dir / "batch_scaling_kiops.svg",
    )

    return {
        "baseline_b32": baseline,
        "batch_sweep": {
            "batches": batches,
            "epoll_syscalls_per_op": epoll_sc,
            "io_uring_syscalls_per_op": uring_sc,
            "epoll_kiops": epoll_kiops,
            "io_uring_kiops": uring_kiops,
            "sqpoll_kiops": sqpoll_kiops,
        },
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
