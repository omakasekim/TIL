"""Unit tests for Year 4 Module 03: Distributed RPC & Circuit Breaker."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y4_03_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestCircuitBreakerRPC(unittest.TestCase):
    def test_circuit_breaker_state_transitions(self) -> None:
        cb = poc.CircuitBreaker(window_size=4, failure_threshold=0.5, cooldown_ticks=5, half_open_probes=2)
        self.assertEqual(cb.state, poc.CBState.CLOSED)
        for t in range(4):
            cb.record(False, tick=t)
        self.assertEqual(cb.state, poc.CBState.OPEN)
        self.assertFalse(cb.allow_request(tick=5))
        self.assertTrue(cb.allow_request(tick=9))
        self.assertEqual(cb.state, poc.CBState.HALF_OPEN)
        cb.record(True, tick=9)
        cb.record(True, tick=10)
        self.assertEqual(cb.state, poc.CBState.CLOSED)

    def test_circuit_breaker_reduces_backend_load_and_tail_latency(self) -> None:
        naive = poc.simulate_rpc("naive_retry", ticks=100, base_rps=12, seed=42)
        cb = poc.simulate_rpc("circuit_breaker", ticks=100, base_rps=12, seed=42)
        self.assertLess(cb["backend_calls"], naive["backend_calls"])
        self.assertLess(cb["p95_ms"], naive["p95_ms"])
        self.assertGreater(cb["shed_fast"], 0)

    def test_half_open_admits_only_the_configured_probes(self) -> None:
        cb = poc.CircuitBreaker(window_size=2, failure_threshold=0.5, cooldown_ticks=1, half_open_probes=3)
        cb.record(False, tick=0)
        cb.record(False, tick=0)
        # 100 callers arrive before any probe has returned
        self.assertEqual(sum(cb.allow_request(tick=5) for _ in range(100)), 3)
        for _ in range(3):
            cb.record(True, tick=6)
        self.assertEqual(cb.state, poc.CBState.CLOSED)
        self.assertTrue(cb.allow_request(tick=6))

    def test_outage_calls_are_counted_inside_the_outage(self) -> None:
        naive = poc.simulate_rpc("naive_retry")
        cb = poc.simulate_rpc("circuit_breaker")
        self.assertEqual((naive["outage_backend_calls"], cb["outage_backend_calls"]), (864, 10))


if __name__ == "__main__":
    unittest.main()
