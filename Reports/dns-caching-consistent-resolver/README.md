# DNS Infrastructure: Hierarchical Recursive Resolver, TTL Cache & Consistent Hashing

> **Level:** Undergraduate Year 3 (Computer Science)

## Overview

Global DNS resolution depends on aggressive TTL-bounded caching to shield root and authoritative servers, combined with consistent hashing to scale distributed resolver clusters without cache stampedes during shard failures. This module implements a resolver that follows Root -> TLD -> Authoritative referrals (an unknown TLD stops at the root, an unknown domain at the TLD server) with TTL-enforced LRU caching and a SHA-256 Consistent Hash Ring with configurable virtual nodes (`vnodes`).

## Architecture

```mermaid
flowchart LR
    Client["DNS Client Query"] --> Ring["Consistent Hash Ring (SHA-256 + Vnodes)"]
    Ring --> Shard["Resolver Shard (TTL-Aware LRU Cache)"]
    Shard -->|"Cache Hit (~0.8 ms)"| Client
    Shard -->|"Cache Miss (~55 ms)"| Root["Root -> TLD -> Authoritative NS"]
    Root --> Shard
```

## Measured Benchmarks

Run `python3 poc.py` to reproduce the exact metrics and regenerate the charts.

### Recursive DNS Resolver TTL Sweep (3,000 Zipfian Queries, 200 Domains)

Hit rates are counted in the simulation. Latency is a cost model: 0.8 ms for a cache hit, 12 + 18 + 25 ms for the three upstream hops.

| Record TTL (s) | Cache Hit Rate (%) | Avg Resolution Latency (ms) |
|---:|---:|---:|
| 0 (No Cache) | 0.00% | 55.00 |
| 10 | 50.60% | 27.57 |
| 60 | 73.43% | 15.20 |
| 300 | 87.13% | 7.77 |

### Cache Key Remapping on 1-of-8 Shard Failure (4,000 Keys)

| Sharding Strategy | Keys Remapped (%) |
|---|---:|
| Modulo Hashing (`hash % N`) | 87.78% |
| Consistent Hashing (`1` vnode) | 8.40% |
| Consistent Hashing (`20` vnodes) | 11.25% |
| Consistent Hashing (`150` vnodes) | 14.10% |

## Visualizations

![DNS Recursive Resolver: Cache Hit Rate & Latency vs. Record TTL](charts/dns_ttl_cache_performance.svg)

![Cache Keys Remapped on 1-of-8 Resolver Shard Failure](charts/consistent_hash_remapping.svg)

## Key Takeaways

- **TTL Caching** on Zipfian traffic reduces average DNS resolution latency by `7.1x` (`55.00 ms -> 7.77 ms` at `TTL=300s`) with an `87.13%` hit rate.
- **Consistent Hashing** restricts cache invalidation during a 1-of-8 shard failure to near the theoretical `1/8 = 12.5%` (`14.10%` at `150` vnodes), whereas naive modulo hashing invalidates `87.78%` of all cached keys.

## Verification

```bash
python3 Reports/dns-caching-consistent-resolver/poc.py
python3 -m unittest discover -s Reports/dns-caching-consistent-resolver -p "test_*.py"
```
