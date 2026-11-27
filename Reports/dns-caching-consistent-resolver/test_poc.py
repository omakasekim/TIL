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


if __name__ == "__main__":
    unittest.main()
