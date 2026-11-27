"""Unit tests for Confidential Computing (TDX & SEV-SNP) Remote Attestation PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd5_tdx_sev_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestConfidentialAttestation(unittest.TestCase):
    def test_tdx_valid_and_attack_rejections(self) -> None:
        hw = poc.ConfidentialHardwareRoot(b"test-root")
        nonce = poc.sha256_hex(b"n1")
        events = [(0, b"fw"), (1, b"kernel"), (3, b"app")]
        q = hw.issue_tdx_quote(b"tdvf", events, tcb_svn=10, report_data=nonce)
        ok, reason = hw.verify_tdx_quote(q, q.mrtd, q.rtmr, nonce, min_tcb_svn=9)
        self.assertTrue(ok)
        self.assertEqual(reason, "OK")

        # Debug policy must be rejected
        q_dbg = hw.issue_tdx_quote(b"tdvf", events, tcb_svn=10, report_data=nonce, debug_enabled=True)
        ok_dbg, r_dbg = hw.verify_tdx_quote(q_dbg, q.mrtd, q.rtmr, nonce, min_tcb_svn=9)
        self.assertFalse(ok_dbg)
        self.assertEqual(r_dbg, "DEBUG_POLICY_FORBIDDEN")

    def test_sev_snp_vmpl_and_tcb_checks(self) -> None:
        hw = poc.ConfidentialHardwareRoot(b"test-root")
        nonce = poc.sha256_hex(b"n2")
        rep = hw.issue_sev_report(b"img", vmpl=0, reported_tcb=12, report_data=nonce)
        ok, reason = hw.verify_sev_report(rep, rep.measurement, nonce, min_tcb=10, required_vmpl=0)
        self.assertTrue(ok)
        self.assertEqual(reason, "OK")

        # Non-zero VMPL rejected
        rep_bad = hw.issue_sev_report(b"img", vmpl=1, reported_tcb=12, report_data=nonce)
        ok_bad, r_bad = hw.verify_sev_report(rep_bad, rep.measurement, nonce, min_tcb=10, required_vmpl=0)
        self.assertFalse(ok_bad)
        self.assertEqual(r_bad, "UNTRUSTED_VMPL")


if __name__ == "__main__":
    unittest.main()
