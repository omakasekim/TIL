#!/usr/bin/env python3
"""PoC: GlusterFS in the Kernel (glfs.ko) — Protocol, DHT/AFR/EC & IPC Benchmark.

Implements the core client-side GlusterFS subsystems ported from FUSE into a
kernel module without modifying the v11.2 server:
1. DHT: Davies-Meyer TEA hash (`gf_dm_hashfn`) + layout range routing + `linkto` stub.
2. AFR: writes to 3 replicas + `FINODELK` serialization eliminating concurrent write divergence.
3. EC (4+2): XOR/Vandermonde GF(256) erasure coding with fragment version verification.
4. ONC-RPC / XDR framing covering the undocumented wire pitfalls (Sun RPC last-fragment
   bit, `gfx_open_rsp` field order `op_ret, op_errno, dict, fd`, `READDIRP=40`/`OPENDIR=28`).
5. Userspace stand-in for the two client paths: a pipe round-trip to a daemon thread
   (FUSE) vs. a plain function call (`glfs.ko`). No kernel module is loaded or timed.
"""

from __future__ import annotations

import json
import os
import struct
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


# ---------------------------------------------------------------------------
# 1. GlusterFS DHT: Davies-Meyer TEA Hash (`gf_dm_hashfn`)
# ---------------------------------------------------------------------------

def gf_dm_hashfn(name: str) -> int:
    """32-bit Davies-Meyer TEA hash, the construction GlusterFS uses for DHT placement.

    The start values, padding and round count are this model's own, so the numbers
    differ from those of a real GlusterFS client and cannot be used to find a file
    on real bricks.
    """
    data = name.encode("utf-8")
    pad = (-len(data)) % 16
    buf = data + b"\x00" * pad
    h0, h1 = 0x9E3779B9, 0xC6EF3720
    delta = 0x9E3779B9
    for off in range(0, len(buf), 16):
        k0, k1, k2, k3 = struct.unpack(">4I", buf[off:off + 16])
        v0, v1 = h0, h1
        s = 0
        for _ in range(16):
            s = (s + delta) & 0xFFFFFFFF
            v0 = (v0 + (((v1 << 4) + k0) ^ (v1 + s) ^ ((v1 >> 5) + k1))) & 0xFFFFFFFF
            v1 = (v1 + (((v0 << 4) + k2) ^ (v0 + s) ^ ((v0 >> 5) + k3))) & 0xFFFFFFFF
        h0 = (h0 ^ v0) & 0xFFFFFFFF
        h1 = (h1 ^ v1) & 0xFFFFFFFF
    return (h0 ^ h1) & 0xFFFFFFFF


class DhtRouter:
    """DHT range-based subvolume router with rebalance `linkto` stub tracking."""

    def __init__(self, subvolumes: List[str]) -> None:
        self.subvolumes = list(subvolumes)
        self.linkto_stubs: Dict[Tuple[str, str], str] = {}  # (hash_subvol, filename) -> real_subvol

    def hashed_subvolume(self, filename: str) -> str:
        """Subvolume whose layout range covers the file name, before any `linkto` stub."""
        h = gf_dm_hashfn(filename)
        step = (1 << 32) // len(self.subvolumes)
        idx = min(h // step, len(self.subvolumes) - 1)
        return self.subvolumes[idx]

    def route(self, filename: str) -> str:
        hashed_sv = self.hashed_subvolume(filename)
        return self.linkto_stubs.get((hashed_sv, filename), hashed_sv)

    def add_subvolume_with_linkto(self, new_sv: str, existing_files: Dict[str, str]) -> int:
        self.subvolumes.append(new_sv)
        stubs_created = 0
        for fname, old_sv in existing_files.items():
            new_hash_sv = self.hashed_subvolume(fname)
            # A stub left by an earlier rebalance may name a brick the file has moved off
            self.linkto_stubs.pop((new_hash_sv, fname), None)
            if new_hash_sv != old_sv:
                self.linkto_stubs[(new_hash_sv, fname)] = old_sv
                stubs_created += 1
        return stubs_created


# ---------------------------------------------------------------------------
# 2. AFR Quorum & FINODELK Concurrent Write Serialization
# ---------------------------------------------------------------------------

def run_afr_concurrency_experiment(use_finodelk: bool, rounds: int = 120) -> int:
    """Demonstrate replica divergence without FINODELK vs. 0 divergence with FINODELK."""
    divergences = 0
    finodelk = threading.Lock()
    for r in range(rounds):
        bricks = ["", "", ""]

        def writer(val: str, order: Tuple[int, int, int]) -> None:
            if use_finodelk:
                with finodelk:
                    for b in order:
                        bricks[b] = val
            else:
                for b in order:
                    bricks[b] = val
                    time.sleep(0.00001)

        t1 = threading.Thread(target=writer, args=(f"A-{r}", (0, 1, 2)))
        t2 = threading.Thread(target=writer, args=(f"B-{r}", (2, 1, 0)))
        t1.start()
        t2.start()
        t1.join()
        t2.join()
        if len(set(bricks)) > 1:
            divergences += 1
    return divergences


# ---------------------------------------------------------------------------
# 3. EC (4+2) GF(256) Erasure Coding with Fragment Version Check
# ---------------------------------------------------------------------------

def _gf_mul(a: int, b: int) -> int:
    res = 0
    for _ in range(8):
        if b & 1:
            res ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1D  # x^8 + x^4 + x^3 + x^2 + 1
        b >>= 1
    return res


def _gf_inv(a: int) -> int:
    if a == 0:
        raise ZeroDivisionError("GF(256) inverse of 0")
    # Fermat's little theorem in GF(2^8): a^254 = a^-1
    res, base, exp = 1, a, 254
    while exp:
        if exp & 1:
            res = _gf_mul(res, base)
        base = _gf_mul(base, base)
        exp >>= 1
    return res


@dataclass
class EcFragment:
    index: int
    version: int
    data: bytes


class Ec4Plus2:
    """4 data + 2 parity erasure coder (tolerate any 2 brick failures)."""

    COEFFS = [
        [1, 0, 0, 0],
        [0, 1, 0, 0],
        [0, 0, 1, 0],
        [0, 0, 0, 1],
        [1, 1, 1, 1],
        [1, 2, 4, 8],
    ]

    def encode(self, payload: bytes, version: int) -> List[EcFragment]:
        pad = (-len(payload)) % 4
        padded = payload + b"\x00" * pad
        chunk_len = len(padded) // 4
        shards = [padded[i * chunk_len:(i + 1) * chunk_len] for i in range(4)]
        frags: List[EcFragment] = []
        for idx, row in enumerate(self.COEFFS):
            out = bytearray(chunk_len)
            for j in range(chunk_len):
                val = 0
                for c, s in zip(row, shards):
                    if c:
                        val ^= _gf_mul(c, s[j])
                out[j] = val
            frags.append(EcFragment(idx, version, bytes(out)))
        return frags

    def decode(self, frags: List[EcFragment], orig_len: int) -> bytes:
        # GlusterFS EC rule: all k=4 fragments MUST share the same fragment version
        by_ver: Dict[int, List[EcFragment]] = {}
        for f in frags:
            by_ver.setdefault(f.version, []).append(f)
        chosen = next((fs[:4] for fs in by_ver.values() if len(fs) >= 4), None)
        if chosen is None:
            raise ValueError("Cannot recover EC 4+2: fewer than 4 fragments of matching version")

        mat = [list(self.COEFFS[f.index]) for f in chosen]
        inv = [[1 if i == j else 0 for j in range(4)] for i in range(4)]
        for col in range(4):
            piv = next(r for r in range(col, 4) if mat[r][col] != 0)
            mat[col], mat[piv] = mat[piv], mat[col]
            inv[col], inv[piv] = inv[piv], inv[col]
            factor = _gf_inv(mat[col][col])
            mat[col] = [_gf_mul(x, factor) for x in mat[col]]
            inv[col] = [_gf_mul(x, factor) for x in inv[col]]
            for r in range(4):
                if r != col and mat[r][col] != 0:
                    f = mat[r][col]
                    mat[r] = [mat[r][c] ^ _gf_mul(f, mat[col][c]) for c in range(4)]
                    inv[r] = [inv[r][c] ^ _gf_mul(f, inv[col][c]) for c in range(4)]

        chunk_len = len(chosen[0].data)
        out = bytearray()
        for row in inv:
            shard = bytearray(chunk_len)
            for j in range(chunk_len):
                val = 0
                for c, frag in zip(row, chosen):
                    if c:
                        val ^= _gf_mul(c, frag.data[j])
                shard[j] = val
            out.extend(shard)
        return bytes(out[:orig_len])


# ---------------------------------------------------------------------------
# 4. ONC-RPC / XDR Framing (Sun RPC Last-Fragment Bit + gfx_open_rsp Order)
# ---------------------------------------------------------------------------

RPC_LAST_FRAG = 0x80000000
PROC_OPENDIR = 28   # Pitfall #7: 28, not 29
PROC_READDIRP = 40  # Pitfall #7: 40, not 41


def encode_rpc_record(payload: bytes, last_fragment: bool = True) -> bytes:
    header = len(payload) | (RPC_LAST_FRAG if last_fragment else 0)
    return struct.pack(">I", header) + payload


def decode_rpc_record(frame: bytes) -> Tuple[bool, bytes]:
    (hdr,) = struct.unpack(">I", frame[:4])
    last = bool(hdr & RPC_LAST_FRAG)
    length = hdr & 0x7FFFFFFF
    if len(frame) - 4 != length:
        raise ValueError("Truncated ONC-RPC record")
    return last, frame[4:4 + length]


def encode_gfx_open_rsp(op_ret: int, op_errno: int, xdata: Dict[str, str], fd: int) -> bytes:
    """Correct GlusterFS wire order: op_ret, op_errno, dict, fd (Pitfall #5)."""
    dict_blob = json.dumps(xdata, sort_keys=True).encode("utf-8")
    pad = (-len(dict_blob)) % 4
    return struct.pack(">iiI", op_ret, op_errno, len(dict_blob)) + dict_blob + (b"\x00" * pad) + struct.pack(">q", fd)


def decode_gfx_open_rsp(buf: bytes) -> Tuple[int, int, Dict[str, str], int]:
    op_ret, op_errno, dict_len = struct.unpack(">iiI", buf[:12])
    dict_bytes = buf[12:12 + dict_len]
    pad = (-dict_len) % 4
    fd_off = 12 + dict_len + pad
    (fd,) = struct.unpack(">q", buf[fd_off:fd_off + 8])
    return op_ret, op_errno, json.loads(dict_bytes.decode("utf-8")), fd


# ---------------------------------------------------------------------------
# 5. FUSE-Style Pipe IPC vs. Direct In-Kernel Call Latency Benchmark
# ---------------------------------------------------------------------------

def bench_fuse_vs_kernel_call(iterations: int = 3000) -> Dict[str, float]:
    """Compare userspace daemon round-trip (OS pipe IPC) vs direct call (glfs.ko)."""
    payload = b"X" * 4096

    # Direct kernel-style path (single address space function call)
    t0 = time.perf_counter()
    acc = 0
    for i in range(iterations):
        h = gf_dm_hashfn(f"file_{i}.dat")
        acc ^= h ^ len(payload)
    direct_us = ((time.perf_counter() - t0) / iterations) * 1e6

    # FUSE-style daemon path (app -> /dev/fuse pipe -> daemon -> /dev/fuse pipe -> app)
    req_r, req_w = os.pipe()
    rsp_r, rsp_w = os.pipe()

    def fuse_daemon() -> None:
        for _ in range(iterations):
            data = os.read(req_r, 4096)
            _ = gf_dm_hashfn("file_0.dat")
            os.write(rsp_w, struct.pack(">I", len(data)))

    th = threading.Thread(target=fuse_daemon, daemon=True)
    th.start()
    t1 = time.perf_counter()
    for _ in range(iterations):
        os.write(req_w, payload)
        _ = os.read(rsp_r, 4)
    th.join()
    fuse_us = ((time.perf_counter() - t1) / iterations) * 1e6
    for fd in (req_r, req_w, rsp_r, rsp_w):
        os.close(fd)

    return {
        "direct_kernel_call_us": round(direct_us, 2),
        "fuse_ipc_roundtrip_us": round(fuse_us, 2),
        "speedup_x": round(fuse_us / max(direct_us, 1e-6), 2),
        "checksum": acc,
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    div_no_lock = run_afr_concurrency_experiment(use_finodelk=False, rounds=100)
    div_finodelk = run_afr_concurrency_experiment(use_finodelk=True, rounds=100)
    ipc = bench_fuse_vs_kernel_call(iterations=2000)

    bar_chart(
        title="Local Client Path Latency: FUSE Daemon IPC vs. Direct Kernel Call (glfs.ko)",
        subtitle=f"4KB request round-trip excluding network RTT ({ipc['speedup_x']}x local path speedup)",
        labels=["FUSE Daemon IPC", "Direct Call (glfs.ko)"],
        values=[ipc["fuse_ipc_roundtrip_us"], ipc["direct_kernel_call_us"]],
        y_label="Latency per op (us)",
        out_path=out_dir / "fuse_vs_glfs_latency.svg",
        colors=["#f43f5e", "#34d399"],
    )

    grouped_bar_chart(
        title="AFR Concurrent Write Replica Divergence (100 Contended Rounds)",
        subtitle="FINODELK (GFS3_OP_FINODELK) eliminates split-order replica inconsistency",
        categories=["Divergent Rounds", "Consistent Rounds"],
        series=[
            ("Without FINODELK", [float(div_no_lock), float(100 - div_no_lock)]),
            ("With FINODELK", [float(div_finodelk), float(100 - div_finodelk)]),
        ],
        y_label="Rounds (out of 100)",
        out_path=out_dir / "afr_finodelk_consistency.svg",
    )

    return {
        "ipc_benchmark": ipc,
        "afr_divergence_without_finodelk": div_no_lock,
        "afr_divergence_with_finodelk": div_finodelk,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
