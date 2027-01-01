"""Unit tests for DNS TTL Resolver and Consistent Hash Ring."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("dns_ch_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestDnsConsistentResolver(unittest.TestCase):
    def test_ttl_expiration_and_hit(self) -> None:
        r = poc.RecursiveDnsResolver(cache_capacity=8)
        r.register("api.test", "192.0.2.1", ttl=10)
        ip1, lat1 = r.resolve("api.test", now=0.0)
        ip2, lat2 = r.resolve("api.test", now=5.0)
        ip3, lat3 = r.resolve("api.test", now=11.0)
        self.assertEqual((ip1, ip2, ip3), ("192.0.2.1", "192.0.2.1", "192.0.2.1"))
        self.assertGreater(lat1, lat2)
        self.assertGreater(lat3, lat2)
        self.assertEqual(r.hits, 1)
        self.assertEqual(r.misses, 2)

    def test_consistent_hashing_minimal_disruption(self) -> None:
        nodes = [f"n{i}" for i in range(8)]
        ring = poc.ConsistentHashRing(nodes, vnodes=100)
        keys = [f"k{i}" for i in range(1000)]
        before = [ring.get_node(k) for k in keys]
        ring.remove_node("n7")
        after = [ring.get_node(k) for k in keys]
        moved = sum(a != b for a, b in zip(before, after)) / len(keys)
        self.assertLess(moved, 0.20)

    def test_referral_walk_stops_at_the_first_server_that_does_not_know(self) -> None:
        r = poc.RecursiveDnsResolver()
        r.register("www.example.com", "192.0.2.7")
        for name, hops, latency in (
            ("www.example.org", 1, 12.0),  # root knows no "org"
            ("www.other.com", 2, 30.0),  # the com server knows no "other.com"
            ("mail.example.com", 3, 55.0),  # the domain's own server knows no "mail"
        ):
            before = r.upstream_hops
            self.assertEqual(r.resolve(name, now=0.0), (None, latency))
            self.assertEqual(r.upstream_hops - before, hops)
        self.assertEqual(r.resolve("www.example.com", now=0.0), ("192.0.2.7", 55.0))

    def test_names_compare_without_case_or_trailing_dot(self) -> None:
        r = poc.RecursiveDnsResolver()
        r.register("API.Test", "192.0.2.1", ttl=10)
        self.assertEqual(r.resolve("api.test.", now=0.0), ("192.0.2.1", 55.0))
        self.assertEqual(r.resolve("Api.TEST", now=1.0), ("192.0.2.1", 0.8))


if __name__ == "__main__":
    unittest.main()
