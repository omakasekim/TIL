# pcap-flow-summarizer

High-Precision TCP Finite-State Machine Tracking and Flow Inter-Arrival Time Moments.

## Overview

Network forensics and security monitoring require behavioral conversation telemetry beyond raw packet counts. `pcap-flow-summarizer` implements pure-Python packet parsing, Layer 4 protocol state-machine tracking, and statistical moment analysis for packet inter-arrival times (IAT).

## Mathematical Formulation: Inter-Arrival Time Moments

For packet arrival timestamps $t_1, t_2, \dots, t_N$, the inter-arrival times are $\Delta t_i = t_{i} - t_{i-1}$:

$$\mu_{\text{IAT}} = \frac{1}{N-1} \sum_{i=2}^{N} \Delta t_i$$

$$\sigma^2_{\text{IAT}} = \frac{1}{N-2} \sum_{i=2}^{N} (\Delta t_i - \mu_{\text{IAT}})^2$$

## Features

- TCP Finite-State Machine: Tracks connection lifecycles (`LISTEN`, `SYN_SENT`, `SYN_RECEIVED`, `ESTABLISHED`, `FIN_WAIT`, `CLOSED`). A connection is `CLOSED` after a reset or once the FINs of both sides are acknowledged; one that was already open when the capture started counts as `ESTABLISHED`.
- High-Resolution IAT Statistics: Computes sample means and variances for jitter analysis, from whole nanoseconds.
- Capture Files: Classic pcap in both byte orders with microsecond or nanosecond timestamps. pcapng files are refused with an error, not read as empty.
- Packets: IPv4 and IPv6 (with extension headers and fragments) over Ethernet, VLAN tags, raw IP, BSD loopback and the Linux `any` device. Other packets are counted and reported as skipped.
- Zero Dependencies: Pure Python standard library implementation.

## Installation

```bash
git clone https://gitlab.com/jk9576/pcap-flow-summarizer.git
cd pcap-flow-summarizer
pip install -e .
```

## CLI Usage

```bash
pcap-flow capture.pcap
```

Sample Output (a generated capture: handshake, request, reply, close):

```
Endpoint A                Endpoint B                Proto    Packets    Bytes      State         Mean IAT       Var IAT
------------------------------------------------------------------------------------------------------------------------
192.0.2.34:80             192.168.1.7:50412         TCP      8          1452       CLOSED        0.008728571s   1.132e-04
```

Bytes are the lengths on the network, also when the capture was cut to a shorter snap length. Exit status: 0, 1 when the file ends in the middle of a packet (the flows up to there are printed), 2 when it cannot be read. The same command works as `python3 -m pcap_flow.cli ...` from the project directory.

## Python API Usage

```python
from pcap_flow import FlowSummarizer

for (ip_a, ip_b, port_a, port_b, protocol), flow in FlowSummarizer.summarize("capture.pcap").items():
    print(ip_a, port_a, ip_b, port_b, protocol, flow.tcp_state.value, flow.mean_iat(), flow.variance_iat())
```

## Running Tests

```bash
python3 -W error -m unittest discover tests
```

## License

MIT License. See LICENSE for details.
