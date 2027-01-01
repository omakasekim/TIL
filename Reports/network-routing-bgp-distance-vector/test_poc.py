"""Unit tests for Distance-Vector Poison Reverse and BGP Path-Vector Routing."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("routing_bgp_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestNetworkRouting(unittest.TestCase):
    def test_poison_reverse_beats_naive_dv(self) -> None:
        r_naive, _ = poc.simulate_dv_failure(poison_reverse=False, max_rounds=25)
        r_pr, _ = poc.simulate_dv_failure(poison_reverse=True, max_rounds=25)
        self.assertLess(r_pr, r_naive)
        self.assertLessEqual(r_pr, 4)

    def test_bgp_prefers_customer_over_peer_and_prevents_loops(self) -> None:
        bgp = poc.BgpNetwork()
        bgp.add_link(10, 20, "peer")
        bgp.add_link(10, 30, "customer")
        bgp.add_link(20, 30, "customer")
        bgp.originate(30, "198.51.100.0/24")
        bgp.converge()
        r10 = bgp.rib[10]["198.51.100.0/24"]
        # AS10 must prefer direct customer route (local_pref=200) over peer route via AS20
        self.assertEqual(r10.as_path, (10, 30))
        self.assertEqual(r10.local_pref, 200)
        self.assertGreater(bgp.loops_dropped, 0)

    def test_bgp_drops_a_route_its_neighbor_has_replaced(self) -> None:
        bgp = poc.BgpNetwork()
        bgp.add_link(1, 9, "customer")
        bgp.add_link(1, 2, "customer")  # AS2 first learns the short path from its provider AS1
        bgp.add_link(2, 3, "customer")  # the longer customer path 2-3-4-9 arrives later and wins
        bgp.add_link(3, 4, "customer")
        bgp.add_link(4, 9, "customer")
        bgp.add_link(2, 5, "customer")
        bgp.originate(9, "10.0.0.0/8")
        bgp.converge()
        self.assertEqual(bgp.rib[2]["10.0.0.0/8"].as_path, (2, 3, 4, 9))
        self.assertEqual(bgp.rib[5]["10.0.0.0/8"].as_path, (5, 2, 3, 4, 9))


if __name__ == "__main__":
    unittest.main()
