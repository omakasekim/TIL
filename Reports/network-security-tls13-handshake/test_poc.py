"""Unit tests for Year 4 Module 07: TLS 1.3 Handshake & Key Schedule."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y4_07_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestTLS13Handshake(unittest.TestCase):
    def test_valid_tls13_handshake_verifies_macs_and_keys(self) -> None:
        res = poc.run_tls13_handshake(inject_downgrade=False)
        self.assertTrue(res.shared_secret_match)
        self.assertTrue(res.server_finished_valid)
        self.assertTrue(res.client_finished_valid)
        self.assertFalse(res.downgrade_detected)
        self.assertEqual(len(res.client_app_key_hex), 32)  # 128-bit AES key
        self.assertNotEqual(res.client_app_key_hex, res.server_app_key_hex)

    def test_downgrade_sentinel_detected(self) -> None:
        res = poc.run_tls13_handshake(inject_downgrade=True)
        self.assertTrue(res.downgrade_detected)

    def test_hkdf_expand_label_deterministic(self) -> None:
        a = poc.hkdf_expand_label(b"\x11" * 32, "key", b"ctx", 16)
        b = poc.hkdf_expand_label(b"\x11" * 32, "key", b"ctx", 16)
        self.assertEqual(a, b)
        self.assertEqual(len(a), 16)


if __name__ == "__main__":
    unittest.main()
