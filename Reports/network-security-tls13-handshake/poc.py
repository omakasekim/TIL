#!/usr/bin/env python3
"""Year 4 Module 07: Network Security — TLS 1.3 (RFC 8446) Handshake & Key Schedule.

Implements:
1. Finite-Field Ephemeral Diffie-Hellman (DHE) key exchange over a 256-bit safe
   prime group (fast pure-Python modular exponentiation with ephemeral secrets).
2. RFC 8446 HKDF-Extract, HKDF-Expand, and HKDF-Expand-Label using SHA-256 HMAC.
3. Full TLS 1.3 Key Schedule derivation:
   Early Secret -> Handshake Secret -> Client/Server Handshake Traffic Secrets ->
   Master Secret -> Client/Server Application Traffic Secrets + Finished MAC verification.
4. Downgrade-attack sentinel detection (RFC 8446 Section 4.1.3 ServerHello.random).
5. Modeled handshake latency (round trips x RTT + measured crypto time) across TLS 1.2 (2-RTT), TLS 1.3 (1-RTT),
   and TLS 1.3 PSK (0-RTT) over varying network RTTs.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import struct
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart

# Largest 256-bit safe prime (p = 2q + 1, q prime): 2^256 - 36113. Fast enough for pure
# Python, and far too small for real finite-field DHE (RFC 7919 starts at 2048 bits).
DH_P = (1 << 256) - 36113
DH_G = 4  # A square, so it generates the subgroup of prime order q
DOWNGRADE_TLS12_SENTINEL = bytes.fromhex("444F574E47524401")  # "DOWNGRD\x01"


def hkdf_extract(salt: bytes, ikm: bytes) -> bytes:
    if not salt:
        salt = b"\x00" * 32
    return hmac.new(salt, ikm, hashlib.sha256).digest()


def hkdf_expand(prk: bytes, info: bytes, length: int) -> bytes:
    out = bytearray()
    t = b""
    counter = 1
    while len(out) < length:
        t = hmac.new(prk, t + info + bytes([counter]), hashlib.sha256).digest()
        out.extend(t)
        counter += 1
    return bytes(out[:length])


def hkdf_expand_label(secret: bytes, label: str, context: bytes, length: int) -> bytes:
    full_label = b"tls13 " + label.encode("ascii")
    hkdf_label = (
        struct.pack("!H", length)
        + struct.pack("!B", len(full_label))
        + full_label
        + struct.pack("!B", len(context))
        + context
    )
    return hkdf_expand(secret, hkdf_label, length)


def derive_secret(secret: bytes, label: str, transcript: bytes) -> bytes:
    t_hash = hashlib.sha256(transcript).digest()
    return hkdf_expand_label(secret, label, t_hash, 32)


@dataclass
class HandshakeResult:
    shared_secret_match: bool
    server_finished_valid: bool
    client_finished_valid: bool
    downgrade_detected: bool
    client_app_key_hex: str
    server_app_key_hex: str
    crypto_ms: float


def run_tls13_handshake(inject_downgrade: bool = False) -> HandshakeResult:
    """Execute a complete 1-RTT TLS 1.3 handshake between Client and Server."""
    t0 = time.perf_counter()

    # 1. ClientHello: ephemeral DH keypair + random
    c_priv = secrets.randbelow(DH_P - 2) + 2
    c_pub = pow(DH_G, c_priv, DH_P)
    c_random = secrets.token_bytes(32)
    client_hello = b"CH|" + c_random + c_pub.to_bytes(32, "big")

    # 2. ServerHello: ephemeral DH keypair + random (optional downgrade sentinel)
    s_priv = secrets.randbelow(DH_P - 2) + 2
    s_pub = pow(DH_G, s_priv, DH_P)
    s_random = secrets.token_bytes(24) + (
        DOWNGRADE_TLS12_SENTINEL if inject_downgrade else secrets.token_bytes(8)
    )
    server_hello = b"SH|" + s_random + s_pub.to_bytes(32, "big")

    # Client inspects ServerHello.random last 8 bytes for RFC 8446 downgrade sentinel
    downgrade_detected = s_random[-8:] == DOWNGRADE_TLS12_SENTINEL

    # Shared ECDHE/DHE secret
    c_shared = pow(s_pub, c_priv, DH_P).to_bytes(32, "big")
    s_shared = pow(c_pub, s_priv, DH_P).to_bytes(32, "big")
    shared_match = hmac.compare_digest(c_shared, s_shared)

    transcript = client_hello + server_hello

    # 3. RFC 8446 Key Schedule (Server & Client derive independently)
    zero_key = b"\x00" * 32
    early_secret = hkdf_extract(b"", zero_key)
    derived_early = derive_secret(early_secret, "derived", b"")

    s_hs_secret = hkdf_extract(derived_early, s_shared)
    c_hs_secret = hkdf_extract(derived_early, c_shared)

    s_hs_traffic = derive_secret(s_hs_secret, "s hs traffic", transcript)
    c_hs_traffic = derive_secret(c_hs_secret, "c hs traffic", transcript)

    # 4. Server Finished MAC
    s_fin_key = hkdf_expand_label(s_hs_traffic, "finished", b"", 32)
    s_verify = hmac.new(s_fin_key, hashlib.sha256(transcript).digest(), hashlib.sha256).digest()
    # Client independently verifies Server Finished
    c_expected_s_fin_key = hkdf_expand_label(
        derive_secret(c_hs_secret, "s hs traffic", transcript), "finished", b"", 32
    )
    c_expected_s_verify = hmac.new(
        c_expected_s_fin_key, hashlib.sha256(transcript).digest(), hashlib.sha256
    ).digest()
    server_fin_ok = hmac.compare_digest(s_verify, c_expected_s_verify)

    transcript_with_sfin = transcript + b"SFIN|" + s_verify

    # 5. Master Secret & Application Traffic Keys
    derived_hs = derive_secret(s_hs_secret, "derived", b"")
    master_secret = hkdf_extract(derived_hs, zero_key)
    s_app_traffic = derive_secret(master_secret, "s ap traffic", transcript_with_sfin)
    c_app_traffic = derive_secret(master_secret, "c ap traffic", transcript_with_sfin)

    c_app_key = hkdf_expand_label(c_app_traffic, "key", b"", 16)
    s_app_key = hkdf_expand_label(s_app_traffic, "key", b"", 16)

    # 6. Client Finished MAC
    c_fin_key = hkdf_expand_label(c_hs_traffic, "finished", b"", 32)
    c_verify = hmac.new(
        c_fin_key, hashlib.sha256(transcript_with_sfin).digest(), hashlib.sha256
    ).digest()
    s_expected_c_fin = hmac.new(
        hkdf_expand_label(derive_secret(s_hs_secret, "c hs traffic", transcript), "finished", b"", 32),
        hashlib.sha256(transcript_with_sfin).digest(),
        hashlib.sha256,
    ).digest()
    client_fin_ok = hmac.compare_digest(c_verify, s_expected_c_fin)

    crypto_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    return HandshakeResult(
        shared_secret_match=shared_match,
        server_finished_valid=server_fin_ok,
        client_finished_valid=client_fin_ok,
        downgrade_detected=downgrade_detected,
        client_app_key_hex=c_app_key.hex(),
        server_app_key_hex=s_app_key.hex(),
        crypto_ms=crypto_ms,
    )


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Average crypto handshake overhead over 20 live handshakes
    hs_runs = [run_tls13_handshake(inject_downgrade=False) for _ in range(20)]
    assert all(r.shared_secret_match and r.server_finished_valid and r.client_finished_valid for r in hs_runs)
    downgrade_test = run_tls13_handshake(inject_downgrade=True)
    assert downgrade_test.downgrade_detected
    avg_crypto_ms = round(sum(r.crypto_ms for r in hs_runs) / len(hs_runs), 3)

    # Total time-to-first-application-byte (TCP 1-RTT + TLS handshake RTT + crypto)
    rtts_ms = [5, 25, 50, 100, 200]
    # The 1.4x and 0.5x compute factors for TLS 1.2 and PSK resumption are assumptions.
    tls12_ttfb = [round(3 * rtt + avg_crypto_ms * 1.4, 2) for rtt in rtts_ms]  # 1 TCP + 2 TLS
    tls13_1rtt = [round(2 * rtt + avg_crypto_ms, 2) for rtt in rtts_ms]        # 1 TCP + 1 TLS
    tls13_0rtt = [round(1 * rtt + avg_crypto_ms * 0.5, 2) for rtt in rtts_ms]  # 1 TCP + 0-RTT PSK

    line_chart(
        title="Time to First Application Byte: TLS 1.2 vs. TLS 1.3 (1-RTT & 0-RTT)",
        subtitle="Model: round trips x RTT (incl. 1 RTT for TCP) + measured HKDF/DHE compute time",
        x_labels=[f"{r}ms" for r in rtts_ms],
        series=[
            ("TLS 1.2 (2-RTT)", tls12_ttfb),
            ("TLS 1.3 (1-RTT)", tls13_1rtt),
            ("TLS 1.3 PSK (0-RTT)", tls13_0rtt),
        ],
        y_label="Total Handshake Latency (ms)",
        out_path=out_dir / "tls_handshake_latency.svg",
    )

    grouped_bar_chart(
        title="Handshake Round-Trips Required Before Application Data",
        subtitle="TLS 1.3 eliminates 1 full network RTT on fresh connections and 2 RTTs on PSK resumption",
        categories=["TLS 1.2 Full", "TLS 1.3 Full", "TLS 1.3 0-RTT PSK"],
        series=[
            ("TLS Handshake RTTs", [2.0, 1.0, 0.0]),
            ("Total RTTs (incl. TCP)", [3.0, 2.0, 1.0]),
        ],
        y_label="Network Round Trips (RTTs)",
        out_path=out_dir / "tls_rtt_comparison.svg",
    )

    return {
        "avg_crypto_ms": avg_crypto_ms,
        "downgrade_sentinel_detected": downgrade_test.downgrade_detected,
        "rtts_ms": rtts_ms,
        "tls12_ttfb_ms": tls12_ttfb,
        "tls13_1rtt_ms": tls13_1rtt,
        "tls13_0rtt_ms": tls13_0rtt,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
