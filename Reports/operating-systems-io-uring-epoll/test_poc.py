"""Unit tests for Year 4 Module 06: io_uring vs. epoll."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y4_06_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestIoUringEpoll(unittest.TestCase):
    def test_ring_buffer_wrap_around_and_backpressure(self) -> None:
        ring = poc.IoUringRing(depth=4)
        for i in range(4):
            self.assertTrue(ring.submit_sqe(poc.SQE(req_id=i, op="READ", fd=1, nbytes=512)))
        self.assertFalse(ring.submit_sqe(poc.SQE(req_id=99, op="READ", fd=1, nbytes=512)))
        self.assertEqual(ring.kernel_process_all(), 4)
        reaped = [ring.reap_cqe() for _ in range(4)]
        self.assertEqual([c.req_id for c in reaped if c], [0, 1, 2, 3])
        self.assertIsNone(ring.reap_cqe())

    def test_io_uring_beats_epoll_and_blocking(self) -> None:
        blk = poc.simulate_io_model("blocking_threads", total_ops=1024, batch_size=32)
        ep = poc.simulate_io_model("epoll", total_ops=1024, batch_size=32)
        ur = poc.simulate_io_model("io_uring", total_ops=1024, batch_size=32)
        sq = poc.simulate_io_model("io_uring_sqpoll", total_ops=1024, batch_size=32)
        self.assertGreater(ep["kiops"], blk["kiops"])
        self.assertGreater(ur["kiops"], ep["kiops"])
        self.assertGreater(sq["kiops"], ur["kiops"])
        self.assertLess(ur["syscalls"], ep["syscalls"])

    def test_full_completion_queue_never_loses_completions(self) -> None:
        ring = poc.IoUringRing(depth=4)
        for i in range(4):
            self.assertTrue(ring.submit_sqe(poc.SQE(req_id=i, op="READ", fd=1, nbytes=1)))
        self.assertEqual(ring.kernel_process_all(), 4)
        for i in range(4, 8):
            self.assertTrue(ring.submit_sqe(poc.SQE(req_id=i, op="READ", fd=1, nbytes=1)))
        self.assertEqual(ring.kernel_process_all(), 0)
        first = [c.req_id for c in iter(ring.reap_cqe, None)]
        self.assertEqual(ring.kernel_process_all(), 4)
        second = [c.req_id for c in iter(ring.reap_cqe, None)]
        self.assertEqual(first + second, list(range(8)))

    def test_latency_covers_the_wait_for_the_batch(self) -> None:
        small = poc.simulate_io_model("io_uring", total_ops=1024, batch_size=1)
        large = poc.simulate_io_model("io_uring", total_ops=1024, batch_size=32)
        self.assertAlmostEqual(small["p99_us"], 0.65 + 0.43, places=6)
        self.assertAlmostEqual(large["p99_us"], 0.65 + 32 * 0.43, places=6)
        self.assertEqual(poc.simulate_io_model("io_uring", 1024, 512)["syscalls"], 2.0)


if __name__ == "__main__":
    unittest.main()
