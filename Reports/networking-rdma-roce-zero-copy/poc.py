#!/usr/bin/env python3
"""Master's Year 2: Networking — RDMA / RoCEv2 Zero-Copy Kernel Bypass vs. Kernel TCP.

Implements:
1. RDMA Memory Registration (`MemoryRegion` with `rkey`), a receive queue and a
   completion queue per node, one-sided `RDMA_WRITE` / `RDMA_READ` verbs that access
   remote user-space memory with 0 remote CPU involvement, and two-sided `SEND` / `RECV`,
   where the remote CPU posts a buffer and takes one completion interrupt per message.
2. End-to-end latency and CPU-cycle cost model comparing Kernel TCP/IP sockets
   (syscalls, user<->kernel copies, sk_buff, TCP/IP stack, IRQ/softirq) against
   RoCEv2 zero-copy RDMA across payload sizes 64 B to 64 KiB on a 100 Gbps link.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


class RDMAProtectionError(PermissionError):
    """Raised when an RDMA verb presents an invalid rkey or out-of-bounds offset."""


class RDMAReceiverNotReadyError(RuntimeError):
    """Raised when a two-sided SEND finds no posted receive buffer that fits."""


@dataclass
class MemoryRegion:
    rkey: int
    buffer: bytearray
    allow_remote_write: bool = True
    allow_remote_read: bool = True


@dataclass
class CompletionEntry:
    wr_id: int
    opcode: str
    num_bytes: int
    status: str = "IBV_WC_SUCCESS"


class RDMAClusterNode:
    """Simulates an RDMA-capable NIC (RNIC) with registered Memory Regions and CQs."""

    def __init__(self, node_id: str) -> None:
        self.node_id = node_id
        self.regions: Dict[int, MemoryRegion] = {}
        self.cq: List[CompletionEntry] = []
        self.rq: List[Tuple[int, bytearray]] = []
        self.cpu_interrupts = 0
        self.dma_bytes_received = 0

    def register_mr(self, rkey: int, size: int, allow_write: bool = True) -> MemoryRegion:
        mr = MemoryRegion(rkey=rkey, buffer=bytearray(size), allow_remote_write=allow_write)
        self.regions[rkey] = mr
        return mr

    def rdma_write(self, wr_id: int, remote: "RDMAClusterNode", rkey: int, offset: int, payload: bytes) -> None:
        """One-sided RDMA WRITE: RNIC DMAs payload into remote MR with 0 remote CPU interrupts."""
        mr = remote.regions.get(rkey)
        if mr is None or not mr.allow_remote_write:
            raise RDMAProtectionError("Invalid rkey or remote write not permitted")
        if offset < 0 or offset + len(payload) > len(mr.buffer):
            raise RDMAProtectionError("RDMA WRITE out of MemoryRegion bounds")
        mr.buffer[offset : offset + len(payload)] = payload
        remote.dma_bytes_received += len(payload)
        # Zero remote CPU interrupts (remote.cpu_interrupts unchanged!)
        self.cq.append(CompletionEntry(wr_id=wr_id, opcode="IBV_WR_RDMA_WRITE", num_bytes=len(payload)))

    def rdma_read(self, wr_id: int, remote: "RDMAClusterNode", rkey: int, offset: int, length: int) -> bytes:
        """One-sided RDMA READ: RNIC fetches directly from remote MR with 0 remote CPU interrupts."""
        mr = remote.regions.get(rkey)
        if mr is None or not mr.allow_remote_read:
            raise RDMAProtectionError("Invalid rkey or remote read not permitted")
        if length < 0 or offset < 0 or offset + length > len(mr.buffer):
            raise RDMAProtectionError("RDMA READ out of MemoryRegion bounds")
        data = bytes(mr.buffer[offset : offset + length])
        self.cq.append(CompletionEntry(wr_id=wr_id, opcode="IBV_WR_RDMA_READ", num_bytes=length))
        return data

    def post_recv(self, wr_id: int, size: int) -> bytearray:
        """Post a receive buffer for the next two-sided SEND from a peer."""
        buf = bytearray(size)
        self.rq.append((wr_id, buf))
        return buf

    def post_send(self, wr_id: int, remote: "RDMAClusterNode", payload: bytes) -> None:
        """Two-sided SEND: fills the peer's oldest receive buffer and interrupts its CPU once."""
        if not remote.rq or len(payload) > len(remote.rq[0][1]):
            raise RDMAReceiverNotReadyError("No posted receive buffer fits the message")
        recv_wr_id, buf = remote.rq.pop(0)
        buf[: len(payload)] = payload
        remote.dma_bytes_received += len(payload)
        remote.cpu_interrupts += 1
        remote.cq.append(CompletionEntry(wr_id=recv_wr_id, opcode="IBV_WC_RECV", num_bytes=len(payload)))
        self.cq.append(CompletionEntry(wr_id=wr_id, opcode="IBV_WR_SEND", num_bytes=len(payload)))


def model_transfer_metrics(payload_bytes: int, link_gbps: float = 100.0) -> Dict[str, float]:
    """Analytical cost model for 100 Gbps RoCEv2 vs Kernel TCP, built on assumed typical costs."""
    wire_serialization_us = (payload_bytes * 8.0) / (link_gbps * 1000.0)  # Gbps -> bits/us * 1000
    fabric_prop_us = 0.8  # ToR switch cut-through + fiber

    # RoCEv2 RDMA: doorbell MMIO + PCIe DMA + NIC hardware transport (0 copies, 0 kernel)
    rdma_nic_dma_us = 1.1 + (payload_bytes / (32.0 * 1024.0)) * 0.9  # ~32 GB/s PCIe Gen4 DMA
    rdma_latency_us = fabric_prop_us + wire_serialization_us + rdma_nic_dma_us
    rdma_cpu_cycles = 180.0  # Doorbell write + CQ poll only (independent of payload size)

    # Kernel TCP/IP: send()/recv() syscalls + 2x memcpy + sk_buff + TCP/IP stack + IRQ/NAPI
    copy_us = 2.0 * (payload_bytes / (20.0 * 1024.0))  # 2x memory copy at ~20 GB/s
    tcp_stack_us = 11.5  # syscall + sk_buff + TCP segmentation + softirq wakeup
    tcp_latency_us = fabric_prop_us + wire_serialization_us + tcp_stack_us + copy_us
    # ~14,000 cycles base (syscalls, IRQ, TCP/IP) + ~0.45 cycles/byte for 2x copy + checksum
    tcp_cpu_cycles = 14000.0 + payload_bytes * 0.45

    return {
        "payload_bytes": float(payload_bytes),
        "rdma_latency_us": round(rdma_latency_us, 2),
        "tcp_latency_us": round(tcp_latency_us, 2),
        "latency_speedup_x": round(tcp_latency_us / rdma_latency_us, 2),
        "rdma_cpu_cycles": round(rdma_cpu_cycles, 1),
        "tcp_cpu_cycles": round(tcp_cpu_cycles, 1),
        "cpu_reduction_x": round(tcp_cpu_cycles / rdma_cpu_cycles, 1),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Functional verification of one-sided RDMA WRITE & READ with 0 remote interrupts
    client = RDMAClusterNode("client")
    server = RDMAClusterNode("server")
    server.register_mr(rkey=0xABCD, size=4096, allow_write=True)
    msg = b"zero-copy-rdma-payload"
    client.rdma_write(1, server, 0xABCD, 64, msg)
    fetched = client.rdma_read(2, server, 0xABCD, 64, len(msg))
    one_sided_interrupts = server.cpu_interrupts
    one_sided_completions = len(client.cq)
    assert fetched == msg and one_sided_interrupts == 0
    server.post_recv(3, 64)
    client.post_send(4, server, msg)

    sizes = [64, 512, 4096, 16384, 65536]
    labels = ["64B", "512B", "4KiB", "16KiB", "64KiB"]
    metrics = [model_transfer_metrics(s) for s in sizes]

    line_chart(
        title="One-Way Transfer Latency: Kernel TCP/IP vs. RoCEv2 RDMA (100 Gbps)",
        subtitle="Kernel bypass + zero-copy DMA eliminates syscall, sk_buff, and copy overhead",
        x_labels=labels,
        series=[
            ("Kernel TCP/IP (us)", [m["tcp_latency_us"] for m in metrics]),
            ("RoCEv2 RDMA Write (us)", [m["rdma_latency_us"] for m in metrics]),
        ],
        y_label="One-Way Latency (us)",
        out_path=out_dir / "rdma_vs_tcp_latency.svg",
    )

    grouped_bar_chart(
        title="Host CPU Cycles per Message: Kernel TCP/IP vs. One-Sided RDMA",
        subtitle="RDMA uses constant ~180 cycles (doorbell + CQ poll); TCP scales linearly with payload copies",
        categories=labels,
        series=[
            ("Kernel TCP/IP (cycles)", [m["tcp_cpu_cycles"] for m in metrics]),
            ("RoCEv2 RDMA (cycles)", [m["rdma_cpu_cycles"] for m in metrics]),
        ],
        y_label="CPU Cycles / Message",
        out_path=out_dir / "rdma_cpu_overhead.svg",
    )

    return {
        "functional_check": {
            "roundtrip_matched": fetched == msg,
            "remote_cpu_interrupts": one_sided_interrupts,
            "cq_completions": one_sided_completions,
            "two_sided_send_interrupts": server.cpu_interrupts - one_sided_interrupts,
        },
        "payload_scaling": metrics,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
