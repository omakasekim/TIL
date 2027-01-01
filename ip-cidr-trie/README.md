# ip-cidr-trie

High-performance binary Radix Trie for IPv4 and IPv6 CIDR matching and egress routing.

## Overview

Evaluating IP addresses against thousands of CIDR blocks using sequential loops introduces significant latency. `ip-cidr-trie` implements a binary Radix Trie (prefix tree) operating on the bits of IPv4 (32-bit) and IPv6 (128-bit) addresses. Runs of bits without a branch are stored in one node (path compression).

It achieves $O(W)$ lookup time where $W$ is the address length (32 or 128 bits), independent of the number of registered CIDR rules, making it ideal for firewall policies, sandbox egress controls, and IP geolocation routing.

## Features

- Constant-Time $O(W)$ Matching: Lookup performance scales independently of routing table rule size.
- Longest-Prefix Matching (LPM): Accurately resolves overlapping subnets (e.g., matching `10.1.2.0/24` over `10.0.0.0/8`).
- Separate Address Families: An IPv4 rule never matches an IPv6 address, and the other way round.
- Arbitrary Payload Binding: Attach arbitrary strings, objects, or actions to matched prefixes.
- Zero Dependencies: Built with Python's standard `socket` and `ipaddress` modules.

## Installation

```bash
git clone https://gitlab.com/jk9576/ip-cidr-trie.git
cd ip-cidr-trie
pip install -e .
```

## CLI Usage

```bash
cidr-trie --rule 10.0.0.0/8=PRIVATE_NET --rule 169.254.0.0/16=METADATA_BLOCKED 169.254.169.254
```

Output:

```
169.254.169.254 -> METADATA_BLOCKED
```

The output is `-> None` if no rule matches, and `-> True` for a rule without `=VALUE`. An invalid address or prefix length prints `error: ...` and exits with status 2.

## Python API Usage

```python
from ip_cidr_trie.trie import RadixTrie

trie = RadixTrie()
trie.insert("10.0.0.0/8", "INTERNAL_CORP")
trie.insert("10.50.0.0/16", "HIGH_SECURITY_ZONE")

action = trie.find_longest_prefix("10.50.12.4")
print(action)  # "HIGH_SECURITY_ZONE"

print(RadixTrie.aggregate_routes(["192.168.0.0/24", "192.168.1.0/24"]))  # ['192.168.0.0/23']
```

## Running Tests

```bash
python -m unittest discover tests
```

## License

MIT License. See LICENSE for details.
