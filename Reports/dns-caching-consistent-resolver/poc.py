#!/usr/bin/env python3
"""DNS Infrastructure: Hierarchical Recursive Resolver, TTL Cache & Consistent Hashing.

Implements:
1. Hierarchical DNS resolution by referral (Root -> TLD -> Authoritative nameserver)
   with TTL-aware LRU caching at the recursive resolver. Each hop has a fixed
   latency cost; no network traffic is sent.
2. Consistent Hash Ring with configurable virtual nodes (vnodes) for sharding DNS cache
   resolvers, comparing key remapping fraction vs. modulo hashing when a shard fails.
"""

from __future__ import annotations

import bisect
import hashlib
import json
import random
import sys
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


@dataclass
class DnsRecord:
    qname: str
    ip: str
    ttl: int


CACHE_HIT_MS = 0.8
ROOT_HOP_MS = 12.0
TLD_HOP_MS = 18.0
AUTH_HOP_MS = 25.0


def normalize_qname(qname: str) -> str:
    """DNS names compare case-insensitively, and a trailing root dot is optional (RFC 4343)."""
    return qname.rstrip(".").lower()


class RecursiveDnsResolver:
    """Hierarchical Root -> TLD -> Auth DNS resolver with TTL-enforced LRU cache."""

    def __init__(self, cache_capacity: int = 128) -> None:
        self.cache_capacity = cache_capacity
        self.cache: OrderedDict[str, Tuple[str, float]] = OrderedDict()  # qname -> (ip, expire_at)
        # tld -> registered domain -> host name -> record: one level per kind of name server
        self.root_zone: Dict[str, Dict[str, Dict[str, DnsRecord]]] = {}
        self.hits = 0
        self.misses = 0
        self.upstream_hops = 0

    def register(self, qname: str, ip: str, ttl: int = 60) -> None:
        name = normalize_qname(qname)
        tld, domain = self._delegation(name)
        zone = self.root_zone.setdefault(tld, {}).setdefault(domain, {})
        zone[name] = DnsRecord(qname=name, ip=ip, ttl=ttl)

    @staticmethod
    def _delegation(name: str) -> Tuple[str, str]:
        labels = name.split(".")
        return labels[-1], ".".join(labels[-2:])

    def _resolve_upstream(self, name: str) -> Tuple[Optional[DnsRecord], float]:
        """Follow referrals from the root. The first server that does not know the name ends the walk."""
        tld, domain = self._delegation(name)
        self.upstream_hops += 1
        latency = ROOT_HOP_MS
        domains = self.root_zone.get(tld)
        if domains is None:
            return None, latency
        self.upstream_hops += 1
        latency += TLD_HOP_MS
        zone = domains.get(domain)
        if zone is None:
            return None, latency
        self.upstream_hops += 1
        return zone.get(name), latency + AUTH_HOP_MS

    def resolve(self, qname: str, now: float) -> Tuple[Optional[str], float]:
        """Resolve qname at timestamp `now`, returning (ip, simulated_latency_ms)."""
        qname = normalize_qname(qname)
        if qname in self.cache:
            ip, exp = self.cache[qname]
            if now < exp:
                self.cache.move_to_end(qname)
                self.hits += 1
                return ip, CACHE_HIT_MS
            del self.cache[qname]

        self.misses += 1
        rec, latency = self._resolve_upstream(qname)
        if rec is None:
            return None, latency
        if len(self.cache) >= self.cache_capacity:
            self.cache.popitem(last=False)
        self.cache[qname] = (rec.ip, now + rec.ttl)
        return rec.ip, latency


class ConsistentHashRing:
    """SHA-256 Consistent Hash Ring with configurable virtual nodes per physical server."""

    def __init__(self, nodes: List[str], vnodes: int = 100) -> None:
        self.vnodes = vnodes
        self.ring: List[int] = []
        self.owner: Dict[int, str] = {}
        for n in nodes:
            self.add_node(n)

    @staticmethod
    def _hash(key: str) -> int:
        return int.from_bytes(hashlib.sha256(key.encode("utf-8")).digest()[:8], "big")

    def add_node(self, node: str) -> None:
        for i in range(self.vnodes):
            h = self._hash(f"{node}#vn{i}")
            if h not in self.owner:
                bisect.insort(self.ring, h)
                self.owner[h] = node

    def remove_node(self, node: str) -> None:
        for i in range(self.vnodes):
            h = self._hash(f"{node}#vn{i}")
            if h in self.owner:
                del self.owner[h]
                idx = bisect.bisect_left(self.ring, h)
                if idx < len(self.ring) and self.ring[idx] == h:
                    self.ring.pop(idx)

    def get_node(self, key: str) -> str:
        h = self._hash(key)
        idx = bisect.bisect_left(self.ring, h)
        if idx == len(self.ring):
            idx = 0
        return self.owner[self.ring[idx]]


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(42)

    # 1. Zipf-like DNS query workload across TTL policies
    domains = [f"svc{i}.example.com" for i in range(200)]
    weights = [1.0 / ((i + 1) ** 1.15) for i in range(200)]
    queries = rng.choices(domains, weights=weights, k=3000)

    ttl_results: Dict[int, Dict[str, float]] = {}
    for ttl in (0, 10, 60, 300):
        res = RecursiveDnsResolver(cache_capacity=128)
        for idx, d in enumerate(domains):
            res.register(d, f"10.0.{idx // 256}.{idx % 256}", ttl=ttl)
        total_lat = 0.0
        for step, q in enumerate(queries):
            _, lat = res.resolve(q, now=step * 0.25)
            total_lat += lat
        ttl_results[ttl] = {
            "hit_rate_pct": round(res.hits / len(queries) * 100.0, 2),
            "avg_latency_ms": round(total_lat / len(queries), 2),
        }

    # 2. Consistent Hashing vs. Modulo Hashing on 1-of-8 node failure
    nodes = [f"dns-shard-{i}" for i in range(8)]
    test_keys = [f"host-{i}.corp.net" for i in range(4000)]

    mod_before = [nodes[ConsistentHashRing._hash(k) % len(nodes)] for k in test_keys]
    nodes_after = nodes[:-1]
    mod_after = [nodes_after[ConsistentHashRing._hash(k) % len(nodes_after)] for k in test_keys]
    mod_remap_pct = round(sum(a != b for a, b in zip(mod_before, mod_after)) / len(test_keys) * 100.0, 2)

    ch_remap: Dict[int, float] = {}
    for vn in (1, 20, 150):
        ring = ConsistentHashRing(nodes, vnodes=vn)
        before = [ring.get_node(k) for k in test_keys]
        ring.remove_node(nodes[-1])
        after = [ring.get_node(k) for k in test_keys]
        ch_remap[vn] = round(sum(a != b for a, b in zip(before, after)) / len(test_keys) * 100.0, 2)

    grouped_bar_chart(
        title="DNS Recursive Resolver: Cache Hit Rate & Latency vs. Record TTL",
        subtitle="Zipfian query trace (3,000 queries, 200 domains): caching slashes avg resolution latency",
        categories=[f"TTL={t}s" for t in (0, 10, 60, 300)],
        series=[
            ("Cache Hit Rate (%)", [ttl_results[t]["hit_rate_pct"] for t in (0, 10, 60, 300)]),
            ("Avg Latency (ms)", [ttl_results[t]["avg_latency_ms"] for t in (0, 10, 60, 300)]),
        ],
        y_label="Percent (%) / Latency (ms)",
        out_path=out_dir / "dns_ttl_cache_performance.svg",
    )

    bar_chart(
        title="Cache Keys Remapped on 1-of-8 Resolver Shard Failure (%)",
        subtitle="Consistent Hashing with 150 vnodes approaches theoretical 1/8 = 12.5% vs. Modulo's ~87%",
        labels=["Modulo Hash", "CH (1 vnode)", "CH (20 vnodes)", "CH (150 vnodes)"],
        values=[mod_remap_pct, ch_remap[1], ch_remap[20], ch_remap[150]],
        y_label="Keys Remapped (%)",
        out_path=out_dir / "consistent_hash_remapping.svg",
        colors=["#f43f5e", "#f59e0b", "#38bdf8", "#34d399"],
    )

    return {
        "ttl_benchmark": {str(k): v for k, v in ttl_results.items()},
        "shard_failure_remap_pct": {"modulo": mod_remap_pct, "ch_v1": ch_remap[1], "ch_v20": ch_remap[20], "ch_v150": ch_remap[150]},
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
