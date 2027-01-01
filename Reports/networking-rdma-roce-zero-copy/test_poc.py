"""Unit tests for Master's Year 2: RDMA / RoCEv2 Zero-Copy Kernel Bypass."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("rdma_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestRDMARoCE(unittest.TestCase):
    def test_one_sided_rdma_write_read_zero_remote_interrupts(self) -> None:
        c = poc.RDMAClusterNode("c")
        s = poc.RDMAClusterNode("s")
        s.register_mr(rkey=42, size=1024, allow_write=True)
        c.rdma_write(1, s, 42, 16, b"hello-roce")
        self.assertEqual(c.rdma_read(2, s, 42, 16, 10), b"hello-roce")
        self.assertEqual(s.cpu_interrupts, 0)
        self.assertEqual(len(c.cq), 2)

    def test_invalid_rkey_and_oob_rejected(self) -> None:
        c = poc.RDMAClusterNode("c")
        s = poc.RDMAClusterNode("s")
        s.register_mr(rkey=7, size=32, allow_write=False)
        with self.assertRaises(poc.RDMAProtectionError):
            c.rdma_write(1, s, 7, 0, b"nope")
        with self.assertRaises(poc.RDMAProtectionError):
            c.rdma_read(2, s, 7, 28, 16)

    def test_rdma_strictly_lower_latency_and_cpu_than_tcp(self) -> None:
        m = poc.model_transfer_metrics(4096)
        self.assertLess(m["rdma_latency_us"], m["tcp_latency_us"] * 0.3)
        self.assertGreater(m["cpu_reduction_x"], 50.0)

    def test_two_sided_send_interrupts_remote_cpu_and_needs_a_buffer(self) -> None:
        c = poc.RDMAClusterNode("c")
        s = poc.RDMAClusterNode("s")
        with self.assertRaises(poc.RDMAReceiverNotReadyError):
            c.post_send(1, s, b"early")
        buf = s.post_recv(2, 8)
        c.post_send(3, s, b"ping")
        self.assertEqual(bytes(buf[:4]), b"ping")
        self.assertEqual(s.cpu_interrupts, 1)
        self.assertEqual([(e.wr_id, e.num_bytes) for e in s.cq], [(2, 4)])

    def test_negative_read_length_rejected(self) -> None:
        c = poc.RDMAClusterNode("c")
        s = poc.RDMAClusterNode("s")
        s.register_mr(rkey=1, size=64)
        with self.assertRaises(poc.RDMAProtectionError):
            c.rdma_read(1, s, 1, 10, -5)
        self.assertEqual(c.cq, [])


if __name__ == "__main__":
    unittest.main()
