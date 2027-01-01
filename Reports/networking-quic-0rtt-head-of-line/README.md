# QUIC 0-RTT Handshake & Head-of-Line (HoL) Blocking Elimination

> **Level:** Master's Year 1

## 1. Technical Overview

QUIC (RFC 9000, the transport foundation of HTTP/3) runs over UDP to solve two structural bottlenecks of TCP+TLS:

- **Merged Crypto+Transport Handshake (1-RTT & 0-RTT):** TCP + TLS 1.2 requires 3 RTTs before application data is sent (4 RTTs to first response byte), and TCP + TLS 1.3 requires 2 RTTs (3 RTTs TTFB). QUIC merges transport and TLS 1.3 key exchange into **1 RTT** (2 RTTs TTFB) and allows resumed sessions to transmit encrypted early application data in **0 RTT** (1 RTT TTFB).
- **Stream-Independent Delivery (Zero Cross-Stream HoL Blocking):** HTTP/2 multiplexes streams onto a single TCP byte stream; any single dropped packet stalls delivery of *all* streams until retransmitted. QUIC frames carry independent per-stream offsets so a lost packet only delays its own stream.

```mermaid
sequenceDiagram
    participant C as Client
    participant S as Server
    Note over C,S: QUIC 0-RTT Resumed Session (1 RTT to First Response)
    C->>S: Initial + 0-RTT Encrypted HTTP/3 Request (Stream 0, 4, 8, 12)
    S-->>C: Handshake + Independent Stream Frames (No Cross-Stream HoL)
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/networking-quic-0rtt-head-of-line/poc.py
python3 -W error -m unittest discover -s Reports/networking-quic-0rtt-head-of-line -v
```

---

## 3. Simulation Results & Visual Analysis

The figures come from a model, not from a network: 3.1 multiplies round trips by the RTT, and 3.2 averages 80 simulated transfers in which TCP and QUIC see the same packet arrivals and a lost packet arrives one RTT later.

### 3.1 Connection Setup + First Response Latency (TTFB)

| Network RTT | TCP + TLS 1.2 | TCP + TLS 1.3 | QUIC 1-RTT | QUIC 0-RTT |
| :--- | ---: | ---: | ---: | ---: |
| 20 ms | 80.0 ms | 60.0 ms | 40.0 ms | **20.0 ms** |
| 50 ms | 200.0 ms | 150.0 ms | 100.0 ms | **50.0 ms** |
| 100 ms | 400.0 ms | 300.0 ms | 200.0 ms | **100.0 ms** |

![QUIC Handshake Latency](charts/quic_handshake_latency.svg)

### 3.2 Head-of-Line Blocking Under Packet Loss (4 Concurrent Streams, 50 ms RTT)

| Packet Loss Rate | HTTP/2 over TCP (ms) | HTTP/3 over QUIC (ms) | HoL Latency Reduction |
| :--- | ---: | ---: | ---: |
| 0% | 102.50 | 102.50 | 0.00% |
| 1% | 113.40 | **105.95** | 6.57% |
| 3% | 127.85 | **111.04** | 13.15% |
| 5% | 137.54 | **117.61** | **14.49%** |

![QUIC HoL Blocking](charts/quic_hol_blocking.svg)
