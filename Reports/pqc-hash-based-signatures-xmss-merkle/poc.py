#!/usr/bin/env python3
"""PhD Year 2: Post-Quantum Hash-Based Signatures (XMSS / WOTS+ / L-Tree / Merkle).

Implements RFC 8391-style XMSS (eXtended Merkle Signature Scheme) over SHA-256:
- WOTS+ (Winternitz One-Time Signature Plus) with configurable Winternitz parameter
  w in {4, 16}, base-w message + checksum encoding, and ADRS-keyed bitmask chaining
- L-tree binary compression of WOTS+ public key chains into a single leaf digest
- Full Merkle authentication tree of height h (2^h one-time signing leaves)
- Stateful leaf-index enforcement preventing catastrophic one-time key reuse
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart

N_BYTES = 16  # 128-bit digest security parameter (truncated SHA-256)


class HashCounter:
    def __init__(self) -> None:
        self.count = 0

    def prf(self, key: bytes, adrs: bytes) -> bytes:
        self.count += 1
        return hashlib.sha256(b"PRF" + key + adrs).digest()[:N_BYTES]

    def f_chain(self, pub_seed: bytes, adrs: bytes, x: bytes) -> bytes:
        """Keyed bitmask-hardened chaining step F(K, X xor BM)."""
        k = self.prf(pub_seed, adrs + b"\x00")
        bm = self.prf(pub_seed, adrs + b"\x01")
        masked = bytes(a ^ b for a, b in zip(x, bm))
        self.count += 1
        return hashlib.sha256(b"F" + k + masked).digest()[:N_BYTES]

    def h_rand(self, pub_seed: bytes, adrs: bytes, left: bytes, right: bytes) -> bytes:
        """Randomized tree hash H(K, (L xor BM_0) || (R xor BM_1))."""
        k = self.prf(pub_seed, adrs + b"\x00")
        bm0 = self.prf(pub_seed, adrs + b"\x01")
        bm1 = self.prf(pub_seed, adrs + b"\x02")
        ml = bytes(a ^ b for a, b in zip(left, bm0))
        mr = bytes(a ^ b for a, b in zip(right, bm1))
        self.count += 1
        return hashlib.sha256(b"H" + k + ml + mr).digest()[:N_BYTES]

    def h_msg(self, r: bytes, root: bytes, idx: int, msg: bytes) -> bytes:
        self.count += 1
        return hashlib.sha256(b"MSG" + r + root + idx.to_bytes(4, "big") + msg).digest()[:N_BYTES]


def wots_params(w: int) -> Tuple[int, int, int]:
    """Return (len_1, len_2, total_len) for Winternitz parameter w in {4, 16}."""
    lg_w = int(math.log2(w))
    assert (1 << lg_w) == w
    len_1 = math.ceil((8 * N_BYTES) / lg_w)
    max_csum = len_1 * (w - 1)
    len_2 = math.floor(math.log(max_csum, w)) + 1
    return len_1, len_2, len_1 + len_2


def base_w(data: bytes, w: int, out_len: int) -> List[int]:
    lg_w = int(math.log2(w))
    mask = w - 1
    out: List[int] = []
    bits = 0
    total = 0
    idx = 0
    for _ in range(out_len):
        if bits == 0:
            total = data[idx]
            idx += 1
            bits = 8
        bits -= lg_w
        out.append((total >> bits) & mask)
    return out


def encode_message_with_checksum(digest: bytes, w: int) -> List[int]:
    len_1, len_2, _ = wots_params(w)
    msg_digits = base_w(digest, w, len_1)
    csum = sum((w - 1) - d for d in msg_digits)
    lg_w = int(math.log2(w))
    # Left-shift checksum so it aligns to byte boundary for base_w
    pad_bits = (8 - ((len_2 * lg_w) % 8)) % 8
    csum_shifted = csum << pad_bits
    csum_bytes_len = math.ceil((len_2 * lg_w) / 8)
    csum_bytes = csum_shifted.to_bytes(csum_bytes_len, "big")
    return msg_digits + base_w(csum_bytes, w, len_2)


def wots_chain(
    hc: HashCounter,
    x: bytes,
    start: int,
    steps: int,
    pub_seed: bytes,
    leaf_idx: int,
    chain_idx: int,
) -> bytes:
    cur = x
    for s in range(start, start + steps):
        adrs = b"WOTS" + leaf_idx.to_bytes(4, "big") + chain_idx.to_bytes(2, "big") + s.to_bytes(2, "big")
        cur = hc.f_chain(pub_seed, adrs, cur)
    return cur


def wots_sk_for_leaf(hc: HashCounter, sk_seed: bytes, leaf_idx: int, total_len: int) -> List[bytes]:
    return [
        hc.prf(sk_seed, b"SK" + leaf_idx.to_bytes(4, "big") + i.to_bytes(2, "big"))
        for i in range(total_len)
    ]


def l_tree(hc: HashCounter, pub_seed: bytes, leaf_idx: int, pk_chains: Sequence[bytes]) -> bytes:
    """Compress WOTS+ public key chains into a single leaf digest via unbalanced binary L-tree."""
    nodes = list(pk_chains)
    height = 0
    while len(nodes) > 1:
        nxt: List[bytes] = []
        for i in range(0, len(nodes) - 1, 2):
            adrs = b"LTREE" + leaf_idx.to_bytes(4, "big") + height.to_bytes(2, "big") + (i // 2).to_bytes(2, "big")
            nxt.append(hc.h_rand(pub_seed, adrs, nodes[i], nodes[i + 1]))
        if len(nodes) % 2 == 1:
            nxt.append(nodes[-1])
        nodes = nxt
        height += 1
    return nodes[0]


@dataclass
class XMSSSignature:
    leaf_idx: int
    r_rand: bytes
    wots_sig: List[bytes]
    auth_path: List[bytes]

    def size_bytes(self) -> int:
        return 4 + len(self.r_rand) + sum(len(s) for s in self.wots_sig) + sum(len(a) for a in self.auth_path)


class XMSSKeyPair:
    def __init__(self, height: int, w: int = 16, seed: bytes = b"xmss-phd-y2-seed") -> None:
        self.height = height
        self.w = w
        self.num_leaves = 1 << height
        _, _, self.total_len = wots_params(w)
        self.sk_seed = hashlib.sha256(seed + b"sk").digest()[:N_BYTES]
        self.sk_prf = hashlib.sha256(seed + b"prf").digest()[:N_BYTES]
        self.pub_seed = hashlib.sha256(seed + b"pub").digest()[:N_BYTES]
        self.next_idx = 0

        hc = HashCounter()
        t0 = time.perf_counter()
        # Build all leaf digests and internal Merkle tree levels
        leaves: List[bytes] = []
        for leaf in range(self.num_leaves):
            sk_chains = wots_sk_for_leaf(hc, self.sk_seed, leaf, self.total_len)
            pk_chains = [
                wots_chain(hc, sk_i, 0, w - 1, self.pub_seed, leaf, ci)
                for ci, sk_i in enumerate(sk_chains)
            ]
            leaves.append(l_tree(hc, self.pub_seed, leaf, pk_chains))

        self.levels: List[List[bytes]] = [leaves]
        cur = leaves
        for lvl in range(height):
            nxt: List[bytes] = []
            for i in range(0, len(cur), 2):
                adrs = b"MERKLE" + lvl.to_bytes(2, "big") + (i // 2).to_bytes(4, "big")
                nxt.append(hc.h_rand(self.pub_seed, adrs, cur[i], cur[i + 1]))
            self.levels.append(nxt)
            cur = nxt

        self.root = self.levels[-1][0]
        self.keygen_hashes = hc.count
        self.keygen_ms = (time.perf_counter() - t0) * 1000.0

    def sign(self, msg: bytes) -> Tuple[XMSSSignature, int]:
        if self.next_idx >= self.num_leaves:
            raise RuntimeError("XMSS one-time signature keys exhausted!")
        idx = self.next_idx
        self.next_idx += 1

        hc = HashCounter()
        r_rand = hc.prf(self.sk_prf, idx.to_bytes(4, "big"))
        digest = hc.h_msg(r_rand, self.root, idx, msg)
        digits = encode_message_with_checksum(digest, self.w)

        sk_chains = wots_sk_for_leaf(hc, self.sk_seed, idx, self.total_len)
        wots_sig = [
            wots_chain(hc, sk_i, 0, d_i, self.pub_seed, idx, ci)
            for ci, (sk_i, d_i) in enumerate(zip(sk_chains, digits))
        ]

        auth_path: List[bytes] = []
        pos = idx
        for lvl in range(self.height):
            sibling = pos ^ 1
            auth_path.append(self.levels[lvl][sibling])
            pos >>= 1

        return XMSSSignature(leaf_idx=idx, r_rand=r_rand, wots_sig=wots_sig, auth_path=auth_path), hc.count

    def verify(self, msg: bytes, sig: XMSSSignature) -> Tuple[bool, int]:
        if sig.leaf_idx < 0 or sig.leaf_idx >= self.num_leaves:
            return False, 0
        if len(sig.wots_sig) != self.total_len or len(sig.auth_path) != self.height:
            return False, 0
        if any(len(part) != N_BYTES for part in [sig.r_rand, *sig.wots_sig, *sig.auth_path]):
            return False, 0  # masking would drop extra bytes and accept an altered signature

        hc = HashCounter()
        digest = hc.h_msg(sig.r_rand, self.root, sig.leaf_idx, msg)
        digits = encode_message_with_checksum(digest, self.w)

        # Complete WOTS+ chains from d_i to w-1 to recover candidate public key
        pk_cand = [
            wots_chain(hc, sig_i, d_i, (self.w - 1) - d_i, self.pub_seed, sig.leaf_idx, ci)
            for ci, (sig_i, d_i) in enumerate(zip(sig.wots_sig, digits))
        ]
        node = l_tree(hc, self.pub_seed, sig.leaf_idx, pk_cand)

        pos = sig.leaf_idx
        for lvl, sib in enumerate(sig.auth_path):
            adrs = b"MERKLE" + lvl.to_bytes(2, "big") + (pos >> 1).to_bytes(4, "big")
            if pos % 2 == 0:
                node = hc.h_rand(self.pub_seed, adrs, node, sib)
            else:
                node = hc.h_rand(self.pub_seed, adrs, sib, node)
            pos >>= 1

        return node == self.root, hc.count


def run_benchmarks() -> Dict[str, object]:
    msg = b"PhD-Y2 Post-Quantum XMSS Benchmark Payload"

    # 1. Tree height scaling with w=16
    height_rows: List[Dict[str, object]] = []
    for h in [2, 3, 4, 5]:
        kp = XMSSKeyPair(height=h, w=16)
        sig, sign_hashes = kp.sign(msg)
        ok, ver_hashes = kp.verify(msg, sig)
        assert ok
        height_rows.append(
            {
                "height": h,
                "max_sigs": 1 << h,
                "sig_bytes": sig.size_bytes(),
                "keygen_hashes": kp.keygen_hashes,
                "sign_hashes": sign_hashes,
                "verify_hashes": ver_hashes,
                "keygen_ms": round(kp.keygen_ms, 2),
            }
        )

    # 2. Winternitz parameter tradeoff (w=4 vs w=16 at height=3)
    w_rows: List[Dict[str, object]] = []
    for w in [4, 16]:
        kp = XMSSKeyPair(height=3, w=w)
        sig, sign_hashes = kp.sign(msg)
        ok, ver_hashes = kp.verify(msg, sig)
        assert ok
        w_rows.append(
            {
                "w": w,
                "wots_chains": kp.total_len,
                "sig_bytes": sig.size_bytes(),
                "sign_hashes": sign_hashes,
                "verify_hashes": ver_hashes,
                "keygen_hashes": kp.keygen_hashes,
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    line_chart(
        title="XMSS Hash Calls vs Merkle Tree Height (w=16)",
        subtitle="KeyGen grows as O(2^h) while Sign and Verify remain O(h) + constant WOTS+",
        x_labels=[f"h={r['height']} ({r['max_sigs']} sigs)" for r in height_rows],
        series=[
            ("KeyGen Hashes", [float(r["keygen_hashes"]) for r in height_rows]),
            ("Sign Hashes", [float(r["sign_hashes"]) for r in height_rows]),
            ("Verify Hashes", [float(r["verify_hashes"]) for r in height_rows]),
        ],
        y_label="SHA-256 Calls",
        out_path=charts_dir / "xmss_tree_height_scaling.svg",
    )

    grouped_bar_chart(
        title="WOTS+ Winternitz Parameter Tradeoff (w=4 vs w=16, h=3)",
        subtitle="Larger w shrinks signature size ~2x at the cost of longer hash chains",
        categories=[f"w={r['w']}" for r in w_rows],
        series=[
            ("Signature Size (Bytes)", [float(r["sig_bytes"]) for r in w_rows]),
            ("Sign Hash Calls", [float(r["sign_hashes"]) for r in w_rows]),
            ("Verify Hash Calls", [float(r["verify_hashes"]) for r in w_rows]),
        ],
        y_label="Bytes / Hash Calls",
        out_path=charts_dir / "xmss_wots_tradeoff.svg",
    )

    return {"height_scaling": height_rows, "winternitz_tradeoff": w_rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
