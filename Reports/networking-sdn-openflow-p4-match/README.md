# SDN Data Plane: OpenFlow Match-Action & P4 Pipeline Classification

> **Level:** Master's Year 1

## 1. Technical Overview

Programmable Software-Defined Networking (SDN) switches (OpenFlow, Open vSwitch, P4) classify packets against large wildcard match-action tables at line rate:

- **Linear TCAM Wildcard Scan (`O(N)`):** Evaluates priority-ordered rules sequentially. Exact and flexible, but software lookup cost grows linearly with rule count.
- **Longest Prefix Match (LPM) Binary Radix Trie (`O(W)`):** Traverses at most `W = 32` bits for IPv4 destination routing, keeping lookup cost logarithmic/bounded regardless of table size.
- **Tuple Space Search (TSS, `O(#Tuples)`):** Partitions wildcard flow rules by their unique `(src_mask, dst_mask, proto_mask)` bitmask tuples into hash tables. A packet probes exactly one hash table per distinct mask tuple (`6` probes in our benchmark) regardless of whether the switch holds 64 or 4,096 rules, while preserving exact priority semantics.

```mermaid
flowchart LR
    Pkt["Incoming Packet (src_ip, dst_ip, proto)"] --> Parser["P4 / OpenFlow Header Parser"]
    Parser --> TSS["Tuple Space Search: Hash Probe per Mask Tuple"]
    Parser --> LPM["LPM Binary Trie: 32-bit Prefix Walk"]
    TSS --> Priority["Highest-Priority Match Selection"]
    LPM --> Priority
    Priority --> Act["Execute Action (FWD_PORT / DROP)"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/networking-sdn-openflow-p4-match/poc.py
python3 -W error -m unittest discover -s Reports/networking-sdn-openflow-p4-match -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Average Classification Operations per Packet vs. Flow-Table Size

| Flow-Table Size | Linear TCAM Scan (ops/pkt) | LPM Binary Trie (ops/pkt) | Tuple Space Search (ops/pkt) |
| :--- | ---: | ---: | ---: |
| 64 Rules | 48.13 | 15.56 | **6.00** |
| 256 Rules | 191.28 | 16.40 | **6.00** |
| 1,024 Rules | 763.01 | 17.46 | **6.00** |
| 4,096 Rules | 2,302.42 | 18.48 | **6.00** |

![SDN Lookup Ops](charts/sdn_lookup_ops.svg)

![P4 Constant Classifiers](charts/p4_constant_classifiers.svg)
