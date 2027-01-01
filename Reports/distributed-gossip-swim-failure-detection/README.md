# Distributed Systems: SWIM Gossip & Failure Detection

> **Level:** Master's Year 2

## 1. Technical Overview

Classical **All-to-All Heartbeat** failure detectors require every node to exchange periodic heartbeats with all $N-1$ peers, incurring $O(N)$ messages per node per period ($O(N^2)$ cluster-wide) and saturating network bandwidth at scale. **SWIM** (Scalable Weakly-consistent Infection-style Process Group Membership) decouples failure detection from membership dissemination:

1. **Constant $O(1)$ Per-Node Probing:** In each protocol period, every node sends a direct `PING` to one randomly selected peer.
2. **Indirect Probing (`PING-REQ`) & Suspicion:** If the direct `PING` times out, the initiator asks $k$ random helper peers to probe the target indirectly, slashing false positives caused by transient asymmetric packet drops. If the helpers fail too, `B` is only *suspected*. The suspicion is gossiped, and a live `B` that hears of it refutes it with a higher incarnation number. Only a suspicion that outlives its timeout becomes a declared death.
3. **Epidemic (Infection-Style) Dissemination:** Confirmed membership updates are piggybacked onto existing `PING`/`ACK` packets rather than broadcast via separate multicast storms, infecting all $N$ alive nodes in $O(\log N)$ protocol periods.

```mermaid
flowchart LR
    A["Node A (Period T)"] -->|"1. Direct PING"| B["Random Target B"]
    B -->|"ACK"| OK["B Alive"]
    B -->|"Timeout"| Helpers["2. PING-REQ to k Random Helpers"]
    Helpers -->|"Indirect Probe"| B
    Helpers -->|"All Fail"| Sus["Suspect B (gossiped)"]
    Sus -->|"Refuted in time"| OK
    Sus -->|"Timeout"| Dead["Mark B Dead"]
    Dead -->|"3. Piggyback Gossip"| Cluster["Epidemic Spread in O(log N) Rounds"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Simulates SWIM failure detection ($k=3$ indirect probes, 5% packet loss) and piggybacked epidemic dissemination after a crash across cluster sizes $N \in \{16, 32, 64, 128, 256\}$, comparing per-node message load against all-to-all heartbeats and measuring false-positive reduction. A second simulation runs the suspicion timeout with refutation on a 20% loss network.
- [`test_poc.py`](test_poc.py): Verifies $O(1)$ per-node message load (`< 6 msgs/node/period` at $N=256$), $O(\log N)$ epidemic dissemination, `> 80%` false-positive reduction via indirect probing, and that suspicion clears live nodes while the real crash is still found.

```bash
uv run --python 3.12 python -W error Reports/distributed-gossip-swim-failure-detection/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/distributed-gossip-swim-failure-detection -v
```

---

## 3. Benchmark Results & Visual Analysis

| Cluster Size ($N$) | All-to-All Load (msgs/node) | SWIM Load (msgs/node) | Dissemination Rounds | $\log_2(N)$ Ref | False Positives (Direct Only) | False Positives (SWIM $k=3$) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `N=16` | 30.0 | **2.67** | 3 | 4.0 | 6 | **0** |
| `N=32` | 62.0 | **2.41** | 5 | 5.0 | 10 | **0** |
| `N=64` | 126.0 | **2.38** | 5 | 6.0 | 15 | **0** |
| `N=128` | 254.0 | **2.29** | 7 | 7.0 | 50 | **0** |
| `N=256` | 510.0 | **2.25** | 6 | 8.0 | 91 | **0** |

In this table a peer counts as failed on its first failed probe (no suspicion timeout).

At $N=256$, SWIM cuts per-node monitoring traffic by **226×** (2.25 vs. 510 msgs/node/period), disseminates crash notifications across the entire cluster in **6 rounds** ($\approx \log_2 N$), and eliminates all 91 transient-loss false positives via $k=3$ indirect probing.

### Suspicion Timeout on a Lossy Network ($N=64$, $k=1$, 20% Packet Loss, 60 Periods)

| Suspicion Timeout (periods) | Live Nodes Wrongly Declared Dead (of 63) | Crash Known by All (period) |
| ---: | ---: | ---: |
| 0 | 60 | 6 |
| 4 | 59 | 9 |
| 8 | 3 | 13 |
| 12 | **0** | 17 |

A timeout shorter than the gossip round trip barely helps: the refutation arrives too late. At 12 periods every false suspicion is refuted, and the real crash is confirmed 11 periods later than with no timeout.

![SWIM Message Scalability](charts/swim_message_scalability.svg)

![SWIM Dissemination Rounds](charts/swim_dissemination_rounds.svg)
