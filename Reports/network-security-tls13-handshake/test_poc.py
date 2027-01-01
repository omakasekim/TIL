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

    def test_dh_group_is_a_safe_prime_with_prime_order_generator(self) -> None:
        def is_prime(n: int) -> bool:
            d, s = n - 1, 0
            while d % 2 == 0:
                d //= 2
                s += 1
            for a in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
                x = pow(a, d, n)
                if x in (1, n - 1):
                    continue
                for _ in range(s - 1):
                    x = x * x % n
                    if x == n - 1:
                        break
                else:
                    return False
            return True

        q = (poc.DH_P - 1) // 2
        self.assertEqual(poc.DH_P.bit_length(), 256)
        self.assertTrue(is_prime(poc.DH_P))
        self.assertTrue(is_prime(q))
        self.assertEqual(pow(poc.DH_G, q, poc.DH_P), 1)

    def test_key_schedule_matches_rfc_vectors(self) -> None:
        # RFC 8448 section 3: early secret without PSK, and the "derived" secret after it
        early = poc.hkdf_extract(b"", b"\x00" * 32)
        self.assertEqual(early.hex(), "33ad0a1c607ec03b09e6cd9893680ce210adf300aa1f2660e1b22e10f170f92a")
        derived = poc.derive_secret(early, "derived", b"")
        self.assertEqual(derived.hex(), "6f2615a108c702c5678f54fc9dbab69716c076189c48250cebeac3576c3611ba")
        # RFC 5869 test case 1
        prk = poc.hkdf_extract(bytes(range(13)), b"\x0b" * 22)
        okm = poc.hkdf_expand(prk, bytes(range(0xF0, 0xFA)), 42)
        self.assertEqual(
            okm.hex(),
            "3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865",
        )


if __name__ == "__main__":
    unittest.main()
