"""Unit tests for Pure-Python AES-128-GCM and RSA-OAEP."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("crypto_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestCryptography(unittest.TestCase):
    def test_fips197_aes128_vector(self) -> None:
        key = bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c")
        pt = bytes.fromhex("3243f6a8885a308d313198a2e0370734")
        ct = poc.aes128_encrypt_block(pt, poc.aes128_expand_key(key))
        self.assertEqual(ct.hex(), "3925841d02dc09fbdc118597196a0b32")

    def test_aes_gcm_roundtrip_and_tamper_detection(self) -> None:
        key = b"0123456789abcdef"
        nonce = b"123456789012"
        msg = b"authenticated-encryption-payload"
        ct, tag = poc.aes128_gcm_encrypt(key, nonce, msg, aad=b"meta")
        self.assertEqual(poc.aes128_gcm_decrypt(key, nonce, ct, tag, aad=b"meta"), msg)
        bad_ct = bytes([ct[0] ^ 1]) + ct[1:]
        with self.assertRaises(ValueError):
            poc.aes128_gcm_decrypt(key, nonce, bad_ct, tag, aad=b"meta")
        with self.assertRaises(ValueError):
            poc.aes128_gcm_decrypt(key, nonce, ct, tag, aad=b"tampered-aad")

    def test_rsa_oaep_roundtrip_and_randomized_ciphertext(self) -> None:
        pub, priv = poc.generate_rsa_keypair(bits=768, seed=99)
        msg = b"session-key-1234"
        c1 = poc.rsa_oaep_encrypt(pub, msg, rng_seed=b"seed-a")
        c2 = poc.rsa_oaep_encrypt(pub, msg, rng_seed=b"seed-b")
        self.assertNotEqual(c1, c2)
        self.assertEqual(poc.rsa_oaep_decrypt(priv, c1), msg)
        self.assertEqual(poc.rsa_oaep_decrypt(priv, c2), msg)


if __name__ == "__main__":
    unittest.main()
