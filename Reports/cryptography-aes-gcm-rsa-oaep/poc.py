#!/usr/bin/env python3
"""Modern Cryptography: Pure-Python AES-128-GCM (AEAD) & RSA-OAEP (SHA-256).

Implements from scratch (Python stdlib only):
1. FIPS-197 AES-128 block cipher (SubBytes, ShiftRows, MixColumns, AddRoundKey, KeyExpansion)
   verified against the official NIST FIPS-197 test vector.
2. NIST SP 800-38D AES-128-GCM Authenticated Encryption with Associated Data (AEAD) using
   CTR mode + GF(2^128) GHASH polynomial MAC with constant-time tag verification.
3. PKCS#1 v2.2 RSA-OAEP with SHA-256 MGF1 padding and deterministic Miller-Rabin prime generation.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import random
import sys
import time
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart

# ---------------------------------------------------------------------------
# 1. FIPS-197 AES-128 Block Cipher
# ---------------------------------------------------------------------------

SBOX = [
    0x63,0x7c,0x77,0x7b,0xf2,0x6b,0x6f,0xc5,0x30,0x01,0x67,0x2b,0xfe,0xd7,0xab,0x76,
    0xca,0x82,0xc9,0x7d,0xfa,0x59,0x47,0xf0,0xad,0xd4,0xa2,0xaf,0x9c,0xa4,0x72,0xc0,
    0xb7,0xfd,0x93,0x26,0x36,0x3f,0xf7,0xcc,0x34,0xa5,0xe5,0xf1,0x71,0xd8,0x31,0x15,
    0x04,0xc7,0x23,0xc3,0x18,0x96,0x05,0x9a,0x07,0x12,0x80,0xe2,0xeb,0x27,0xb2,0x75,
    0x09,0x83,0x2c,0x1a,0x1b,0x6e,0x5a,0xa0,0x52,0x3b,0xd6,0xb3,0x29,0xe3,0x2f,0x84,
    0x53,0xd1,0x00,0xed,0x20,0xfc,0xb1,0x5b,0x6a,0xcb,0xbe,0x39,0x4a,0x4c,0x58,0xcf,
    0xd0,0xef,0xaa,0xfb,0x43,0x4d,0x33,0x85,0x45,0xf9,0x02,0x7f,0x50,0x3c,0x9f,0xa8,
    0x51,0xa3,0x40,0x8f,0x92,0x9d,0x38,0xf5,0xbc,0xb6,0xda,0x21,0x10,0xff,0xf3,0xd2,
    0xcd,0x0c,0x13,0xec,0x5f,0x97,0x44,0x17,0xc4,0xa7,0x7e,0x3d,0x64,0x5d,0x19,0x73,
    0x60,0x81,0x4f,0xdc,0x22,0x2a,0x90,0x88,0x46,0xee,0xb8,0x14,0xde,0x5e,0x0b,0xdb,
    0xe0,0x32,0x3a,0x0a,0x49,0x06,0x24,0x5c,0xc2,0xd3,0xac,0x62,0x91,0x95,0xe4,0x79,
    0xe7,0xc8,0x37,0x6d,0x8d,0xd5,0x4e,0xa9,0x6c,0x56,0xf4,0xea,0x65,0x7a,0xae,0x08,
    0xba,0x78,0x25,0x2e,0x1c,0xa6,0xb4,0xc6,0xe8,0xdd,0x74,0x1f,0x4b,0xbd,0x8b,0x8a,
    0x70,0x3e,0xb5,0x66,0x48,0x03,0xf6,0x0e,0x61,0x35,0x57,0xb9,0x86,0xc1,0x1d,0x9e,
    0xe1,0xf8,0x98,0x11,0x69,0xd9,0x8e,0x94,0x9b,0x1e,0x87,0xe9,0xce,0x55,0x28,0xdf,
    0x8c,0xa1,0x89,0x0d,0xbf,0xe6,0x42,0x68,0x41,0x99,0x2d,0x0f,0xb0,0x54,0xbb,0x16,
]

RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36]


def _xtime(a: int) -> int:
    return ((a << 1) ^ 0x1B) & 0xFF if (a & 0x80) else (a << 1)


def aes128_expand_key(key: bytes) -> List[bytes]:
    assert len(key) == 16
    w = [list(key[i * 4 : (i + 1) * 4]) for i in range(4)]
    for i in range(4, 44):
        temp = list(w[i - 1])
        if i % 4 == 0:
            temp = [SBOX[b] for b in temp[1:] + temp[:1]]
            temp[0] ^= RCON[i // 4 - 1]
        w.append([w[i - 4][j] ^ temp[j] for j in range(4)])
    return [bytes(sum(w[r * 4 : (r + 1) * 4], [])) for r in range(11)]


def aes128_encrypt_block(block: bytes, round_keys: List[bytes]) -> bytes:
    s = [b ^ k for b, k in zip(block, round_keys[0])]
    for r in range(1, 11):
        # SubBytes
        s = [SBOX[b] for b in s]
        # ShiftRows (column-major state)
        s = [
            s[0], s[5], s[10], s[15],
            s[4], s[9], s[14], s[3],
            s[8], s[13], s[2], s[7],
            s[12], s[1], s[6], s[11],
        ]
        # MixColumns (skipped on final round)
        if r < 10:
            for c in range(0, 16, 4):
                a0, a1, a2, a3 = s[c], s[c + 1], s[c + 2], s[c + 3]
                t = a0 ^ a1 ^ a2 ^ a3
                s[c] = a0 ^ t ^ _xtime(a0 ^ a1)
                s[c + 1] = a1 ^ t ^ _xtime(a1 ^ a2)
                s[c + 2] = a2 ^ t ^ _xtime(a2 ^ a3)
                s[c + 3] = a3 ^ t ^ _xtime(a3 ^ a0)
        rk = round_keys[r]
        s = [s[i] ^ rk[i] for i in range(16)]
    return bytes(s)


# ---------------------------------------------------------------------------
# 2. AES-128-GCM (CTR + GF(2^128) GHASH)
# ---------------------------------------------------------------------------

def _gf128_mul(x: int, y: int) -> int:
    z = 0
    v = y
    for i in range(127, -1, -1):
        if (x >> i) & 1:
            z ^= v
        lsb = v & 1
        v >>= 1
        if lsb:
            v ^= 0xE1000000000000000000000000000000
    return z


def _ghash(h_int: int, aad: bytes, ct: bytes) -> bytes:
    def pad16(b: bytes) -> bytes:
        rem = len(b) % 16
        return b if rem == 0 else b + b"\x00" * (16 - rem)

    data = pad16(aad) + pad16(ct) + (len(aad) * 8).to_bytes(8, "big") + (len(ct) * 8).to_bytes(8, "big")
    y = 0
    for i in range(0, len(data), 16):
        blk = int.from_bytes(data[i : i + 16], "big")
        y = _gf128_mul(y ^ blk, h_int)
    return y.to_bytes(16, "big")


def aes128_gcm_encrypt(key: bytes, nonce: bytes, plaintext: bytes, aad: bytes = b"") -> Tuple[bytes, bytes]:
    assert len(nonce) == 12
    rks = aes128_expand_key(key)
    h_int = int.from_bytes(aes128_encrypt_block(b"\x00" * 16, rks), "big")
    j0 = nonce + b"\x00\x00\x00\x01"
    s_j0 = aes128_encrypt_block(j0, rks)

    ct = bytearray()
    ctr = 2
    for i in range(0, len(plaintext), 16):
        chunk = plaintext[i : i + 16]
        ks = aes128_encrypt_block(nonce + ctr.to_bytes(4, "big"), rks)
        ct.extend(a ^ b for a, b in zip(chunk, ks))
        ctr += 1
    ct_bytes = bytes(ct)
    gh = _ghash(h_int, aad, ct_bytes)
    tag = bytes(a ^ b for a, b in zip(gh, s_j0))
    return ct_bytes, tag


def aes128_gcm_decrypt(key: bytes, nonce: bytes, ciphertext: bytes, tag: bytes, aad: bytes = b"") -> bytes:
    assert len(nonce) == 12
    rks = aes128_expand_key(key)
    h_int = int.from_bytes(aes128_encrypt_block(b"\x00" * 16, rks), "big")
    j0 = nonce + b"\x00\x00\x00\x01"
    s_j0 = aes128_encrypt_block(j0, rks)
    expected = bytes(a ^ b for a, b in zip(_ghash(h_int, aad, ciphertext), s_j0))
    if not hmac.compare_digest(expected, tag):
        raise ValueError("AES-GCM authentication tag mismatch")

    pt = bytearray()
    ctr = 2
    for i in range(0, len(ciphertext), 16):
        chunk = ciphertext[i : i + 16]
        ks = aes128_encrypt_block(nonce + ctr.to_bytes(4, "big"), rks)
        pt.extend(a ^ b for a, b in zip(chunk, ks))
        ctr += 1
    return bytes(pt)


# ---------------------------------------------------------------------------
# 3. RSA-OAEP (SHA-256 + MGF1)
# ---------------------------------------------------------------------------

def _is_probable_prime(n: int, rng: random.Random, rounds: int = 12) -> bool:
    if n < 2 or n % 2 == 0 or n == 3:
        return n in (2, 3)
    d, s = n - 1, 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for _ in range(rounds):
        a = rng.randrange(2, n - 1)
        x = pow(a, d, n)
        if x == 1 or x == n - 1:
            continue
        for _ in range(s - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def generate_rsa_keypair(bits: int = 1024, seed: int = 42) -> Tuple[Tuple[int, int], Tuple[int, int]]:
    rng = random.Random(seed)
    e = 65537
    half = bits // 2

    def gen_prime() -> int:
        while True:
            # Two top bits set: the product of two such primes always has the full bit length
            cand = rng.getrandbits(half) | (3 << (half - 2)) | 1
            if _is_probable_prime(cand, rng):
                return cand

    while True:
        p = gen_prime()
        q = gen_prime()
        if p == q:
            continue
        phi = (p - 1) * (q - 1)
        if phi % e != 0:
            n = p * q
            d = pow(e, -1, phi)
            return (n, e), (n, d)


def _mgf1_sha256(seed: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        out.extend(hashlib.sha256(seed + counter.to_bytes(4, "big")).digest())
        counter += 1
    return bytes(out[:length])


def rsa_oaep_encrypt(pub: Tuple[int, int], msg: bytes, rng_seed: bytes) -> bytes:
    n, e = pub
    k = (n.bit_length() + 7) // 8
    hlen = 32
    assert len(msg) <= k - 2 * hlen - 2
    lhash = hashlib.sha256(b"").digest()
    ps = b"\x00" * (k - len(msg) - 2 * hlen - 2)
    db = lhash + ps + b"\x01" + msg
    seed = hashlib.sha256(rng_seed).digest()
    db_mask = _mgf1_sha256(seed, k - hlen - 1)
    masked_db = bytes(a ^ b for a, b in zip(db, db_mask))
    seed_mask = _mgf1_sha256(masked_db, hlen)
    masked_seed = bytes(a ^ b for a, b in zip(seed, seed_mask))
    em = b"\x00" + masked_seed + masked_db
    c = pow(int.from_bytes(em, "big"), e, n)
    return c.to_bytes(k, "big")


def rsa_oaep_decrypt(priv: Tuple[int, int], ct: bytes) -> bytes:
    n, d = priv
    k = (n.bit_length() + 7) // 8
    hlen = 32
    c = int.from_bytes(ct, "big")
    if len(ct) != k or c >= n or k < 2 * hlen + 2:
        raise ValueError("OAEP decryption error")
    em = pow(c, d, n).to_bytes(k, "big")
    masked_seed = em[1 : 1 + hlen]
    masked_db = em[1 + hlen :]
    seed = bytes(a ^ b for a, b in zip(masked_seed, _mgf1_sha256(masked_db, hlen)))
    db = bytes(a ^ b for a, b in zip(masked_db, _mgf1_sha256(seed, k - hlen - 1)))
    label_ok = hmac.compare_digest(db[:hlen], hashlib.sha256(b"").digest())
    sep = db.find(b"\x01", hlen)
    padding_ok = sep != -1 and not any(db[hlen:sep])
    # RFC 8017, 7.1.2: every failure must look the same, or the answer leaks the plaintext
    if em[0] != 0 or not label_ok or not padding_ok:
        raise ValueError("OAEP decryption error")
    return db[sep + 1 :]


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Verify official FIPS-197 Appendix B test vector
    fips_key = bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c")
    fips_pt = bytes.fromhex("3243f6a8885a308d313198a2e0370734")
    fips_ct = aes128_encrypt_block(fips_pt, aes128_expand_key(fips_key))
    assert fips_ct.hex() == "3925841d02dc09fbdc118597196a0b32"

    # Benchmark AES-128-GCM scaling across payload sizes
    nonce = b"\x01" * 12
    payload_sizes = [64, 256, 1024, 2048]
    gcm_ms: List[float] = []
    for sz in payload_sizes:
        data = bytes((i * 31) & 0xFF for i in range(sz))
        t0 = time.perf_counter()
        ct, tag = aes128_gcm_encrypt(fips_key, nonce, data, aad=b"header")
        pt = aes128_gcm_decrypt(fips_key, nonce, ct, tag, aad=b"header")
        gcm_ms.append(round((time.perf_counter() - t0) * 1000.0, 3))
        assert pt == data

    # Benchmark RSA-OAEP (768-bit & 1024-bit hybrid session key wrap; SHA-256 OAEP needs k >= 82B)
    rsa_times: Dict[str, float] = {}
    for bits in (768, 1024):
        pub, priv = generate_rsa_keypair(bits=bits, seed=42)
        t0 = time.perf_counter()
        ct = rsa_oaep_encrypt(pub, fips_key, rng_seed=b"ephemeral-seed")
        t_enc = (time.perf_counter() - t0) * 1000.0
        t1 = time.perf_counter()
        rec = rsa_oaep_decrypt(priv, ct)
        t_dec = (time.perf_counter() - t1) * 1000.0
        assert rec == fips_key
        rsa_times[f"rsa{bits}_enc_ms"] = round(t_enc, 3)
        rsa_times[f"rsa{bits}_dec_ms"] = round(t_dec, 3)

    line_chart(
        title="Pure-Python AES-128-GCM Encrypt+Decrypt Latency vs. Payload Size",
        subtitle="Linear scaling across CTR block encryption and GF(2^128) GHASH authentication",
        x_labels=[f"{s}B" for s in payload_sizes],
        series=[("AES-128-GCM Round-Trip (ms)", gcm_ms)],
        y_label="Latency (ms)",
        out_path=out_dir / "aes_gcm_scaling.svg",
    )

    bar_chart(
        title="RSA-OAEP (SHA-256) 16-Byte Key Wrap: Encrypt vs. Decrypt Latency",
        subtitle="Small public exponent (e=65537) makes encryption far faster than private-key decryption",
        labels=["RSA-768 Enc", "RSA-768 Dec", "RSA-1024 Enc", "RSA-1024 Dec"],
        values=[rsa_times["rsa768_enc_ms"], rsa_times["rsa768_dec_ms"], rsa_times["rsa1024_enc_ms"], rsa_times["rsa1024_dec_ms"]],
        y_label="Latency (ms)",
        out_path=out_dir / "rsa_oaep_latency.svg",
        colors=["#38bdf8", "#f59e0b", "#34d399", "#f43f5e"],
    )

    return {
        "fips197_verified": True,
        "aes_gcm_ms": dict(zip([str(s) for s in payload_sizes], gcm_ms)),
        "rsa_oaep_ms": rsa_times,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
