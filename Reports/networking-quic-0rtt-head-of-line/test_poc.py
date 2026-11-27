"""Unit tests for Masters-Y1 Module 14: QUIC 0-RTT & Head-of-Line Blocking."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("m14_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestQUIC(unittest.TestCase):
    def test_handshake_ordering(self) -> None:
        r = poc.handshake_first_byte_ms(50.0)
        self.assertLess(r["quic_0rtt_ms"], r["quic_1rtt_ms"])
        self.assertLess(r["quic_1rtt_ms"], r["tcp_tls13_ms"])
        self.assertLess(r["tcp_tls13_ms"], r["tcp_tls12_ms"])

    def test_zero_loss_matches_tcp_and_quic(self) -> None:
        res = poc.simulate_multiplexed_streams(loss_rate=0.0, num_streams=4, packets_per_stream=10, trials=20, seed=1)
        self.assertAlmostEqual(res["tcp_http2_ms"], res["quic_http3_ms"], places=2)

    def test_quic_eliminates_hol_under_packet_loss(self) -> None:
        res = poc.simulate_multiplexed_streams(loss_rate=0.05, num_streams=4, packets_per_stream=20, rtt_ms=50.0, trials=80, seed=7)
        self.assertLess(res["quic_http3_ms"], res["tcp_http2_ms"])
        self.assertGreater(res["hol_reduction_pct"], 5.0)


if __name__ == "__main__":
    unittest.main()
