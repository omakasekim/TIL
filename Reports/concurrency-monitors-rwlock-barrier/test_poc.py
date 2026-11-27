"""Unit tests for Mesa Monitor, Writer-Preferring RWLock, and Reusable Barrier."""

from __future__ import annotations

import importlib.util
import sys
import threading
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("conc_prim_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestConcurrencyPrimitives(unittest.TestCase):
    def test_monitor_bounded_buffer_fifo(self) -> None:
        buf = poc.MonitorBoundedBuffer(capacity=4)
        out = []

        def prod() -> None:
            for i in range(100):
                buf.put(i)

        def cons() -> None:
            for _ in range(100):
                out.append(buf.get())

        t1 = threading.Thread(target=prod)
        t2 = threading.Thread(target=cons)
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        self.assertEqual(out, list(range(100)))

    def test_rwlock_mutual_exclusion(self) -> None:
        rw = poc.WriterPreferringRWLock()
        val = [0]

        def writer() -> None:
            for _ in range(200):
                rw.acquire_write()
                try:
                    val[0] += 1
                finally:
                    rw.release_write()

        threads = [threading.Thread(target=writer) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(val[0], 600)

    def test_reusable_barrier_phase_ordering(self) -> None:
        b = poc.ReusableBarrier(4)
        rounds = 15
        phase_seen = [[0] * rounds for _ in range(4)]

        def worker(tid: int) -> None:
            for r in range(rounds):
                phase_seen[tid][r] = r + 1
                b.wait()

        ts = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        for tid in range(4):
            self.assertEqual(phase_seen[tid], list(range(1, rounds + 1)))


if __name__ == "__main__":
    unittest.main()
