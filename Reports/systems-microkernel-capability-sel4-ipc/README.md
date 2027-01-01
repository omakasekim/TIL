# seL4-Style Capability Microkernel & Fastpath Synchronous IPC

> **Level:** PhD Year 2

## 1. Technical Overview

The formally verified **seL4** microkernel enforces fine-grained isolation and zero ambient authority using unforgeable **Capabilities** stored in kernel-protected **CNodes**:

- **Monotone Rights Attenuation & Immutable Badges:** `mint()` derives child capabilities whose rights are strictly attenuated (`parent.rights & mask`) and optionally attaches a server-identifying badge that cannot be forged or re-badged by downstream holders.
- **Capability Derivation Tree (CDT) & Transitive Revocation:** Every delegation edge is recorded in the CDT. Calling `revoke()` on a parent capability transitively invalidates the entire delegated subtree in $O(|\text{subtree}|)$ time, eliminating dangling authority. `mint()` refuses an occupied destination slot, so no capability can be replaced while its descendants live on.
- **Fastpath vs Slowpath Synchronous IPC:** Short `Call`/`ReplyRecv` messages ($\le 4$ register words, zero capability transfers) execute on the register-only **Fastpath** (~195–210 cycles), avoiding IPC buffer copies and full scheduler overhead incurred by the **Slowpath** (>4 words or `GRANT` cap transfers).

```mermaid
flowchart TD
    Root["Root Endpoint Cap (ALL Rights)"] -->|"mint(WRITE, badge=0x42)"| Client["Client Cap in CNode"]
    Client -->|"mint(READ)"| Sub["Delegated Sub-Cap (CDT Child)"]
    Client -->|"ipc_call <= 4 words"| Fast["Fastpath IPC (~210 cycles, Register-Only)"]
    Client -->|"ipc_call > 4 words / GRANT"| Slow["Slowpath IPC (Buffer Copy + Cap Transfer)"]
    Root -->|"revoke()"| CDT["Transitive CDT Walk: Invalidates Client & Sub"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/systems-microkernel-capability-sel4-ipc/poc.py
python3 -W error -m unittest discover -s Reports/systems-microkernel-capability-sel4-ipc -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Modeled Synchronous IPC Cost: Fastpath vs Slowpath

Cycles come from a fixed cost model (fastpath `190 + 5` per word; slowpath `620 + 28` per word `+ 140` per transferred capability), not from a running kernel. A call that transfers a capability always takes the slowpath.

| Payload (Words) | Path Taken | Standard Call/Reply (Cycles) | With Cap Transfer (`GRANT`) (Cycles) |
| :--- | :--- | ---: | ---: |
| 1 | Fastpath | 195 | 788 |
| 2 | Fastpath | 200 | 816 |
| 4 | Fastpath | 210 | 872 |
| 8 | Slowpath | 844 | 984 |
| 16 | Slowpath | 1068 | 1208 |
| 32 | Slowpath | 1516 | 1656 |

### 3.2 Capability Derivation Tree (CDT) Transitive Revocation Scaling

| Delegated Descendants ($N$) | Capabilities Revoked | Revocation Latency (ms) |
| :--- | ---: | ---: |
| 16 | 16 | 0.0062 |
| 64 | 64 | 0.0123 |
| 128 | 128 | 0.0197 |
| 256 | 256 | 0.0374 |
| 512 | 512 | 0.0802 |

![seL4 IPC Fastpath vs Slowpath](charts/sel4_ipc_fastpath_vs_slowpath.svg)

![seL4 CDT Revocation Scaling](charts/sel4_cdt_revoke_scaling.svg)
