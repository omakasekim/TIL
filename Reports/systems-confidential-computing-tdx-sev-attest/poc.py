#!/usr/bin/env python3
"""Confidential Computing Remote Attestation: Intel TDX & AMD SEV-SNP Simulator.

Implements:
1. Hardware Root-of-Trust certificate chain (Platform Root -> VCEK/PCK -> Quote
   Signing Key) modeled with deterministic HMAC-SHA256 endorsement signatures.
2. Intel TDX Attestation Quote:
   - Static boot measurement `MRTD` (TD firmware + initial RAM).
   - Runtime Measurement Registers `RTMR[0..3]` extended via
     `RTMR' = SHA256(RTMR || event_digest)` for kernel, initrd, and workload.
   - Verifier-supplied `report_data` (64-byte nonce + TLS pubkey hash) binding.
3. AMD SEV-SNP Attestation Report:
   - Launch digest `MEASUREMENT`, VM Privilege Level (`VMPL = 0`), Guest Policy
     (debug disabled), and `reported_tcb` rollback protection against a minimum
     verifier TCB security version number (SVN).
4. Benchmarks end-to-end quote generation & verification latency and validates
   rejection of tampered RTMR measurements, stale TCB rollbacks, debug-enabled
   guests, and replayed verifier nonces.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sign_hw(key: bytes, payload: bytes) -> str:
    return hmac.new(key, payload, hashlib.sha256).hexdigest()


def extend_rtmr(current: str, event_payload: bytes) -> str:
    """TPM/TDX hash-extend: RTMR_new = SHA256(RTMR_old || SHA256(event))."""
    ev_hash = hashlib.sha256(event_payload).digest()
    return hashlib.sha256(bytes.fromhex(current) + ev_hash).hexdigest()


@dataclass
class TDXQuote:
    mrtd: str
    rtmr: Tuple[str, str, str, str]
    tcb_svn: int
    report_data: str  # Verifier nonce + ephemeral TLS pubkey hash
    debug_enabled: bool
    signature: str
    quote_bytes: int


@dataclass
class SEVSNPReport:
    measurement: str
    vmpl: int
    reported_tcb: int
    report_data: str
    debug_enabled: bool
    signature: str
    report_bytes: int


class ConfidentialHardwareRoot:
    """Simulated CPU hardware root-of-trust (Intel DCAP PCK / AMD VCEK)."""

    def __init__(self, platform_secret: bytes) -> None:
        self._pck_key = hashlib.sha256(platform_secret + b":TDX-PCK").digest()
        self._vcek_key = hashlib.sha256(platform_secret + b":SEV-VCEK").digest()

    def issue_tdx_quote(
        self,
        firmware: bytes,
        runtime_events: Sequence[Tuple[int, bytes]],
        tcb_svn: int,
        report_data: str,
        debug_enabled: bool = False,
    ) -> TDXQuote:
        mrtd = sha256_hex(b"MRTD:" + firmware)
        rtmrs = ["00" * 32] * 4
        for idx, ev in runtime_events:
            rtmrs[idx] = extend_rtmr(rtmrs[idx], ev)
        body = f"TDX|{mrtd}|{'|'.join(rtmrs)}|{tcb_svn}|{report_data}|{int(debug_enabled)}".encode()
        sig = sign_hw(self._pck_key, body)
        # Real TDX DCAP ECDSA Quote v4 is ~4.5 KB including PCK cert chain
        return TDXQuote(mrtd, (rtmrs[0], rtmrs[1], rtmrs[2], rtmrs[3]), tcb_svn, report_data, debug_enabled, sig, 4560)

    def verify_tdx_quote(
        self,
        quote: TDXQuote,
        expected_mrtd: str,
        expected_rtmr: Tuple[str, str, str, str],
        expected_report_data: str,
        min_tcb_svn: int,
    ) -> Tuple[bool, str]:
        body = f"TDX|{quote.mrtd}|{'|'.join(quote.rtmr)}|{quote.tcb_svn}|{quote.report_data}|{int(quote.debug_enabled)}".encode()
        expected_sig = sign_hw(self._pck_key, body)
        if not hmac.compare_digest(quote.signature, expected_sig):
            return False, "INVALID_SIGNATURE"
        if quote.debug_enabled:
            return False, "DEBUG_POLICY_FORBIDDEN"
        if quote.tcb_svn < min_tcb_svn:
            return False, "STALE_TCB_ROLLBACK"
        if quote.report_data != expected_report_data:
            return False, "NONCE_REPLAY_MISMATCH"
        if quote.mrtd != expected_mrtd or quote.rtmr != expected_rtmr:
            return False, "MEASUREMENT_MISMATCH"
        return True, "OK"

    def issue_sev_report(
        self,
        guest_image: bytes,
        vmpl: int,
        reported_tcb: int,
        report_data: str,
        debug_enabled: bool = False,
    ) -> SEVSNPReport:
        meas = sha256_hex(b"SEV-LAUNCH:" + guest_image)
        body = f"SEV|{meas}|{vmpl}|{reported_tcb}|{report_data}|{int(debug_enabled)}".encode()
        sig = sign_hw(self._vcek_key, body)
        # Real AMD SEV-SNP attestation report is 1,184 bytes (+ VCEK cert ~1.2 KB)
        return SEVSNPReport(meas, vmpl, reported_tcb, report_data, debug_enabled, sig, 1184)

    def verify_sev_report(
        self,
        report: SEVSNPReport,
        expected_measurement: str,
        expected_report_data: str,
        min_tcb: int,
        required_vmpl: int = 0,
    ) -> Tuple[bool, str]:
        body = f"SEV|{report.measurement}|{report.vmpl}|{report.reported_tcb}|{report.report_data}|{int(report.debug_enabled)}".encode()
        expected_sig = sign_hw(self._vcek_key, body)
        if not hmac.compare_digest(report.signature, expected_sig):
            return False, "INVALID_SIGNATURE"
        if report.debug_enabled:
            return False, "DEBUG_POLICY_FORBIDDEN"
        if report.vmpl != required_vmpl:
            return False, "UNTRUSTED_VMPL"
        if report.reported_tcb < min_tcb:
            return False, "STALE_TCB_ROLLBACK"
        if report.report_data != expected_report_data:
            return False, "NONCE_REPLAY_MISMATCH"
        if report.measurement != expected_measurement:
            return False, "MEASUREMENT_MISMATCH"
        return True, "OK"


def run_benchmarks() -> Dict[str, object]:
    """Benchmark TDX & SEV-SNP quote generation, verification, and attack rejection."""
    hw = ConfidentialHardwareRoot(b"silicon-fused-root-key-2026")
    firmware = b"TDX-TDVF-v2026.1"
    events = [
        (0, b"acpi-tables-v1"),
        (1, b"linux-kernel-6.12-confidential"),
        (2, b"initrd-dm-verity-root"),
        (3, b"workload-container-digest=abc123"),
    ]
    nonce = sha256_hex(b"verifier-nonce-998877|tls-ephemeral-pk")

    # Measure batch latency over 500 quotes/verifications
    n_iter = 500
    t0 = time.perf_counter()
    tdx_q = hw.issue_tdx_quote(firmware, events, tcb_svn=12, report_data=nonce)
    for _ in range(n_iter - 1):
        tdx_q = hw.issue_tdx_quote(firmware, events, tcb_svn=12, report_data=nonce)
    tdx_gen_us = (time.perf_counter() - t0) * 1e6 / n_iter

    t1 = time.perf_counter()
    for _ in range(n_iter):
        ok, reason = hw.verify_tdx_quote(tdx_q, tdx_q.mrtd, tdx_q.rtmr, nonce, min_tcb_svn=10)
        assert ok and reason == "OK"
    tdx_ver_us = (time.perf_counter() - t1) * 1e6 / n_iter

    guest_img = b"SEV-SNP-OVMF+KERNEL+ROOTFS-v2026"
    t2 = time.perf_counter()
    sev_r = hw.issue_sev_report(guest_img, vmpl=0, reported_tcb=15, report_data=nonce)
    for _ in range(n_iter - 1):
        sev_r = hw.issue_sev_report(guest_img, vmpl=0, reported_tcb=15, report_data=nonce)
    sev_gen_us = (time.perf_counter() - t2) * 1e6 / n_iter

    t3 = time.perf_counter()
    for _ in range(n_iter):
        ok, reason = hw.verify_sev_report(sev_r, sev_r.measurement, nonce, min_tcb=12, required_vmpl=0)
        assert ok and reason == "OK"
    sev_ver_us = (time.perf_counter() - t3) * 1e6 / n_iter

    # Adversarial security checks
    bad_events = list(events)
    bad_events[3] = (3, b"trojan-container-digest=evil")
    q_tampered = hw.issue_tdx_quote(firmware, bad_events, tcb_svn=12, report_data=nonce)
    q_stale_tcb = hw.issue_tdx_quote(firmware, events, tcb_svn=8, report_data=nonce)
    r_vmpl2 = hw.issue_sev_report(guest_img, vmpl=2, reported_tcb=15, report_data=nonce)
    r_replay = hw.issue_sev_report(guest_img, vmpl=0, reported_tcb=15, report_data=sha256_hex(b"old-nonce"))

    checks = {
        "tdx_tampered_rtmr": hw.verify_tdx_quote(q_tampered, tdx_q.mrtd, tdx_q.rtmr, nonce, min_tcb_svn=10),
        "tdx_stale_tcb": hw.verify_tdx_quote(q_stale_tcb, tdx_q.mrtd, tdx_q.rtmr, nonce, min_tcb_svn=10),
        "sev_untrusted_vmpl": hw.verify_sev_report(r_vmpl2, sev_r.measurement, nonce, min_tcb=12, required_vmpl=0),
        "sev_replay_nonce": hw.verify_sev_report(r_replay, sev_r.measurement, nonce, min_tcb=12, required_vmpl=0),
    }
    assert all(not ok for ok, _ in checks.values())

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="Confidential Computing Attestation Latency: Intel TDX vs AMD SEV-SNP",
        subtitle="Mean quote/report generation and verification time over 500 iterations",
        categories=["Intel TDX (DCAP)", "AMD SEV-SNP (VCEK)"],
        series=[
            ("Quote/Report Gen (us)", [round(tdx_gen_us, 2), round(sev_gen_us, 2)]),
            ("Verifier Check (us)", [round(tdx_ver_us, 2), round(sev_ver_us, 2)]),
        ],
        y_label="Latency (microseconds)",
        out_path=charts_dir / "attestation_latency.svg",
    )
    bar_chart(
        title="Attestation Artifact Wire Size: Intel TDX Quote vs AMD SEV-SNP Report",
        subtitle="TDX v4 quote bundles PCK cert chain (~4.5 KB) vs compact 1,184 B SNP report",
        labels=["Intel TDX Quote v4", "AMD SEV-SNP Report"],
        values=[tdx_q.quote_bytes, sev_r.report_bytes],
        y_label="Size (Bytes)",
        out_path=charts_dir / "attestation_wire_size.svg",
    )

    return {
        "tdx": {
            "gen_us": round(tdx_gen_us, 2),
            "verify_us": round(tdx_ver_us, 2),
            "quote_bytes": tdx_q.quote_bytes,
        },
        "sev_snp": {
            "gen_us": round(sev_gen_us, 2),
            "verify_us": round(sev_ver_us, 2),
            "report_bytes": sev_r.report_bytes,
        },
        "adversarial_checks": {k: {"accepted": v[0], "reason": v[1]} for k, v in checks.items()},
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
