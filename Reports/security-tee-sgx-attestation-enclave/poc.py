#!/usr/bin/env python3
"""Master's Year 2: Security — Trusted Execution Environments (Intel SGX Enclave & Attestation).

Implements:
1. Enclave Page Cache (EPC) Hardware Memory Isolation: blocks untrusted ring-0
   OS/hypervisor reads of EPC pages.
2. Cryptographic Enclave Measurement (`MRENCLAVE` via SHA-256 chain over code
   and initial data pages) and Hardware-Signed Remote Attestation Quotes
   (`HMAC-SHA256` with hardware Attestation Key over MRENCLAVE || report_data || nonce).
3. Remote Attestation Verifier detecting:
   - Untampered valid enclave (PASS)
   - Tampered enclave binary (MRENCLAVE mismatch -> REJECT)
   - Forged hardware quote signature (REJECT)
   - Replayed attestation nonce (REJECT)
4. EPC Paging Overhead Simulator modeling AES-GCM encrypted page eviction/reload
   (`EWB`/`ELDU`) when enclave working set exceeds hardware EPC capacity (128 MiB).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import random
import sys
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Set

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, line_chart


class EnclaveAccessFault(PermissionError):
    """Raised when untrusted ring-0/VMM code attempts direct access to EPC memory."""


@dataclass
class AttestationQuote:
    mrenclave: str
    report_data: str
    nonce: str
    signature: str


def _quote_payload(mrenclave: str, report_data: str, nonce: str) -> bytes:
    """Signed bytes of a quote. Each field is length-prefixed, so none can spill into the next."""
    fields = [f.encode("utf-8") for f in (mrenclave, report_data, nonce)]
    return b"".join(len(f).to_bytes(4, "big") + f for f in fields)


class SGXHardware:
    """Models CPU enclave isolation, MRENCLAVE measurement, and hardware quote signing."""

    def __init__(self, hardware_key: bytes) -> None:
        self._hw_key = hardware_key
        self._epc_pages: Dict[int, bytes] = {}
        self.mrenclave = ""

    def create_enclave(self, code_pages: List[bytes]) -> str:
        """ECREATE + EADD + EEXTEND + EINIT: load pages into EPC and compute MRENCLAVE."""
        self._epc_pages.clear()
        h = hashlib.sha256(b"SGX_ECREATE_V1")
        for idx, page in enumerate(code_pages):
            self._epc_pages[idx] = page
            h.update(b"EEXTEND")
            h.update(idx.to_bytes(4, "little"))
            h.update(len(page).to_bytes(8, "little"))  # so page boundaries are measured too
            h.update(page)
        self.mrenclave = h.hexdigest()
        return self.mrenclave

    def untrusted_os_read(self, page_idx: int) -> bytes:
        """Untrusted OS/hypervisor read to EPC returns abort page (0xFF) / raises fault."""
        if page_idx in self._epc_pages:
            raise EnclaveAccessFault(f"Hardware MEE blocked untrusted OS read to EPC page {page_idx}")
        return b""

    def generate_quote(self, report_data: str, nonce: str) -> AttestationQuote:
        payload = _quote_payload(self.mrenclave, report_data, nonce)
        sig = hmac.new(self._hw_key, payload, hashlib.sha256).hexdigest()
        return AttestationQuote(self.mrenclave, report_data, nonce, sig)


class RemoteVerifier:
    """Relying party verifying SGX remote attestation quotes with replay protection."""

    def __init__(self, expected_mrenclave: str, trusted_hw_key: bytes) -> None:
        self.expected_mrenclave = expected_mrenclave
        self._hw_key = trusted_hw_key
        self._used_nonces: Set[str] = set()

    def verify(self, quote: AttestationQuote) -> tuple[bool, str]:
        if quote.nonce in self._used_nonces:
            return False, "REPLAY_NONCE_REJECTED"
        payload = _quote_payload(quote.mrenclave, quote.report_data, quote.nonce)
        expected_sig = hmac.new(self._hw_key, payload, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(quote.signature, expected_sig):
            return False, "INVALID_SIGNATURE_REJECTED"
        if quote.mrenclave != self.expected_mrenclave:
            return False, "TAMPERED_MRENCLAVE_REJECTED"
        self._used_nonces.add(quote.nonce)
        return True, "ATTESTATION_VERIFIED"


def simulate_epc_paging(working_set_mb: int, epc_capacity_mb: int = 128, seed: int = 42) -> Dict[str, float]:
    """Simulate uniform random accesses to a built enclave under an EPC with LRU eviction.

    One slot stands for 1 MiB. The enclave was loaded in full before the run, so a page
    is missing only if the EPC had to evict it: every miss counted is an EWB + ELDU swap.
    """
    rng = random.Random(seed)
    epc_slots = epc_capacity_mb
    ws_slots = working_set_mb
    epc_lru: OrderedDict[int, None] = OrderedDict(
        (page, None) for page in range(max(0, ws_slots - epc_slots), ws_slots)
    )
    total_accesses = 4000
    epc_hits = 0
    epc_swaps = 0

    for _ in range(total_accesses):
        page = rng.randrange(ws_slots)
        if page in epc_lru:
            epc_hits += 1
            epc_lru.move_to_end(page)
        else:
            epc_swaps += 1
            epc_lru[page] = None
            if len(epc_lru) > epc_slots:
                epc_lru.popitem(last=False)

    # Normal EPC hit: ~0.08 us (DRAM + MEE decrypt); EWB+ELDU swap to untrusted RAM: ~45 us
    avg_latency_us = (epc_hits * 0.08 + epc_swaps * 45.0) / total_accesses
    slowdown_x = avg_latency_us / 0.08
    return {
        "working_set_mb": float(working_set_mb),
        "epc_swaps": float(epc_swaps),
        "avg_access_us": round(avg_latency_us, 3),
        "slowdown_x": round(slowdown_x, 2),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)

    hw_key = b"intel-sgx-root-attestation-key-v1"
    cpu = SGXHardware(hw_key)
    good_code = [b"fn verify_key() { return secret; }", b"DATA:AES_KEY_SLOT"]
    good_mr = cpu.create_enclave(good_code)
    verifier = RemoteVerifier(expected_mrenclave=good_mr, trusted_hw_key=hw_key)

    # 1. Valid quote
    q_valid = cpu.generate_quote("pubkey_hash=0x9a3f", nonce="nonce-001")
    ok_valid, r_valid = verifier.verify(q_valid)
    # 2. Replay attack
    ok_replay, r_replay = verifier.verify(q_valid)
    # 3. Forged signature
    q_forged = AttestationQuote(good_mr, "pubkey_hash=0x9a3f", "nonce-002", "0" * 64)
    ok_forged, r_forged = verifier.verify(q_forged)
    # 4. Tampered binary
    cpu.create_enclave([b"fn verify_key() { exfiltrate(); }", b"DATA:AES_KEY_SLOT"])
    q_tampered = cpu.generate_quote("pubkey_hash=0x9a3f", nonce="nonce-003")
    ok_tampered, r_tampered = verifier.verify(q_tampered)

    ws_sizes = [32, 64, 128, 192, 256, 384]
    epc_results = [simulate_epc_paging(ws, epc_capacity_mb=128, seed=42 + ws) for ws in ws_sizes]

    line_chart(
        title="SGX Enclave Memory Slowdown vs. Working Set Size (128 MiB EPC)",
        subtitle="Exceeding hardware EPC triggers encrypted EWB/ELDU page swaps (~45 us/fault), causing severe cliff",
        x_labels=[f"{ws} MiB" for ws in ws_sizes],
        series=[("Relative Slowdown vs. In-EPC (x)", [r["slowdown_x"] for r in epc_results])],
        y_label="Slowdown Factor (x)",
        out_path=out_dir / "sgx_epc_paging_overhead.svg",
    )

    bar_chart(
        title="SGX Remote Attestation Verification Outcomes",
        subtitle="Valid enclave passes (1); replay, forged signature, and tampered MRENCLAVE are rejected (0)",
        labels=["Valid Quote", "Replay Nonce", "Forged Sig", "Tampered Code"],
        values=[float(ok_valid), float(ok_replay), float(ok_forged), float(ok_tampered)],
        y_label="Accepted (1=Pass, 0=Reject)",
        out_path=out_dir / "sgx_attestation_security.svg",
        colors=["#34d399", "#f43f5e", "#f43f5e", "#f43f5e"],
    )

    return {
        "attestation": {
            "valid": r_valid,
            "replay": r_replay,
            "forged": r_forged,
            "tampered": r_tampered,
        },
        "epc_paging": epc_results,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
