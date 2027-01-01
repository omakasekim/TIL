# dns-propagation-tracker

Cross-resolver DNS lookup and propagation diagnostic tool.

## Overview

When DNS records are updated, changes propagate across global recursive resolvers at varying rates due to TTL caching and upstream synchronizations. `dns-propagation-tracker` queries multiple global public anycast DNS resolvers (Cloudflare, Google, Quad9, OpenDNS) directly for A (IPv4) records via raw UDP socket datagrams (RFC 1035) to measure propagation status.

## Features

- Raw RFC 1035 Datagram Construction: Formats binary DNS query packets without third-party libraries (such as dnspython).
- Multi-Resolver Validation: Simultaneously inspects responses from Cloudflare (`1.1.1.1`), Google (`8.8.8.8`), Quad9 (`9.9.9.9`), and OpenDNS (`208.67.222.222`).
- Discrepancy Flagging: Groups the resolvers by the A records they return and reports resolution failures (NXDOMAIN, SERVFAIL, timeouts, missing A record).
- Strict Parsing: Checks that an answer matches the query's random ID and question, and rejects malformed packets, including compression pointer loops.
- Zero Dependencies: Uses standard `socket` and `struct` modules.

## Installation

```bash
git clone https://gitlab.com/jk9576/dns-propagation-tracker.git
cd dns-propagation-tracker
pip install -e .
```

## CLI Usage

```bash
dns-track example.com
```

Sample Output:

```
Cloudflare   (1.1.1.1        ): OK - Answer Count: 1
Google       (8.8.8.8        ): OK - Answer Count: 1
Quad9        (9.9.9.9        ): OK - Answer Count: 1
OpenDNS      (208.67.222.222 ): OK - Answer Count: 1
```

While a change is spreading, the resolvers disagree and the output ends like this (example values):

```
DISCREPANCY: resolvers returned different A records
  Cloudflare, Google, Quad9: 192.0.2.10
  OpenDNS: 198.51.100.7
```

Large sites often give each resolver different addresses on purpose (load balancing, CDNs), so a discrepancy is not always a pending change.

| Exit status | Meaning |
| :--- | :--- |
| 0 | every resolver answered with the same A records |
| 1 | a resolver failed, or the records differ |
| 2 | invalid host name or option |

`Answer Count` includes the CNAME records on the way to the address. `--timeout SECONDS` (default 2) applies to each of the two attempts.

## Python API Usage

```python
from dns_tracker.tracker import DNSTracker

tracker = DNSTracker()
ok, result = tracker.query_resolver("example.com", "1.1.1.1")
print(f"Cloudflare resolution: {result}")

response = tracker.lookup("example.com", "1.1.1.1")  # parsed records, or an exception
for record in response.answers:
    print(record.record_type, record.ttl, record.data)
```

## Running Tests

```bash
python -m unittest discover tests
```

## License

MIT License. See LICENSE for details.
