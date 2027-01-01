# GlusterFS in the Kernel (`glfs.ko`): Zero-Server-Change FUSE-to-Kernel Porting

> **Level:** Master's Year 2 / Kernel Filesystems & Storage Research

## 1. Technical Overview

Unlike NFS/SMB (server-managed placement) or CephFS/Lustre (dedicated MDS), GlusterFS delegates placement (`DHT`), replication (`AFR`), and erasure coding (`EC`) entirely to the client `xlator` graph. Moving the client from FUSE into an out-of-tree kernel module (`glfs.ko`) removes `/dev/fuse` IPC, daemon wakeups, and context switches while keeping existing GlusterFS `v11.2` servers unmodified.

```mermaid
flowchart TB
    App["Application"] --> VFS["Linux VFS (file_system_type / file_operations / inode_operations)"]
    VFS -->|"FUSE Path"| DevFuse["/dev/fuse + Daemon Context Switch"] --> Xl["Userspace xlator Stack"] --> RPC1["ONC-RPC / XDR"]
    VFS -->|"glfs.ko Path (Single Address Space)"| Core["Fixed Kernel Objects: k_dht / k_afr / k_ec / k_rlk"] --> RPC2["Custom Kernel ONC-RPC / XDR (k_tcp / k_rdma)"]
    RPC1 --> Bricks["Unmodified GlusterFS v11.2 Bricks"]
    RPC2 --> Bricks
```

### Architecture & Wire-Protocol Findings
- **Fixed Kernel Objects:** Replaces dynamic `xlator` graph traversal with static kernel subsystems (`k_dht`, `k_afr`, `k_ec`, `k_rlk`); maps 128-bit `GFID` directly to kernel `inode` and `volfile` to superblock configuration with generation-based `admission` and `FENCED` states.
- **Module Composition:** VFS/FOP/cache (36%), Cluster algorithms (31%), Custom ONC-RPC/XDR/TCP/RDMA transport without kernel `sunrpc` (28%), Config control (5%).
- **7 Undocumented Wire-Protocol Pitfalls:**
  1. Missing Sun RPC `last-fragment` bit (`0x80000000`) → brick hangs silently.
  2. Missing `SETVOLUME` `username`/`password` auth dict → handshake rejected.
  3. `SETVOLUME` dict key/version mismatch (`fops-version`, `client-version`, `opversion`).
  4. Incomplete `FOP v400` conversion (`"version not available"`).
  5. `gfx_open_rsp` XDR field order is `op_ret, op_errno, dict, fd` (decoding `fd` before variable-length `dict` corrupts the stream).
  6. `gfx_dict_skip` handling non-empty dictionaries.
  7. Procedure numbers: `OPENDIR = 28` (not 29), `READDIRP = 40` (not 41).

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py):
  - `gf_dm_hashfn()` Davies-Meyer TEA hash (same construction as GlusterFS, but its own start values and rounds, so hash values differ from a real client's) + `DhtRouter` with rebalance `linkto` stubs.
  - `AFR` concurrent writer test comparing lockless writes vs. `FINODELK` (`GFS3_OP_FINODELK`) serialization.
  - `Ec4Plus2` GF(256) erasure coder enforcing GlusterFS's matching `fragment version` decode constraint.
  - `ONC-RPC` record framing (`0x80000000` last-fragment bit) + `gfx_open_rsp` wire codec.
  - Userspace stand-in for the two client paths: an OS pipe round-trip to a daemon thread (FUSE) vs. a plain Python function call (`glfs.ko`).
- [`test_poc.py`](test_poc.py): Verifies DHT determinism & `linkto` routing, 2-brick EC recovery & version-mismatch rejection, ONC-RPC/XDR round-trip, and 0-divergence `FINODELK` serialization.

```bash
python3 Reports/03-glusterfs-kernel-glfs/poc.py
python3 -W error -m unittest discover -s Reports/03-glusterfs-kernel-glfs -v
```

---

## 3. Benchmark Results & Visual Analysis

| Metric | FUSE / Lockless Baseline | `glfs.ko` / `FINODELK` | Improvement |
| :--- | ---: | ---: | :--- |
| Client Path Stand-In (Python pipe round-trip vs. function call) | 9.66 µs | **5.58 µs** | **1.73x faster** |
| AFR Concurrent Write Divergences (100 rounds) | 100 / 100 | **0 / 100** | **100% eliminated** |
| EC 4+2 Recovery (2 Data Bricks Lost) | — | Exact byte-for-byte | Rejects mismatched fragment versions |

The latency row times Python code on one machine. It shows the cost of the extra daemon hop, not the speed of a real FUSE mount or of a loaded `glfs.ko`. Its numbers vary from run to run. The lockless divergence count depends on thread timing and can come out slightly below 100; with the lock it is always 0.

![FUSE IPC vs Direct Kernel Call](charts/fuse_vs_glfs_latency.svg)

![AFR FINODELK Consistency](charts/afr_finodelk_consistency.svg)
