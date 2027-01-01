"""Unit tests for Pure-Python AES-128-GCM and RSA-OAEP."""

from __future__ import annotations

import importlib.util
import random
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


    def test_gcm_published_vectors(self) -> None:
        # Test cases 1, 2 and 4 of the GCM specification (AES-128)
        zero_key, zero_nonce = bytes(16), bytes(12)
        self.assertEqual(poc.aes128_gcm_encrypt(zero_key, zero_nonce, b"")[1].hex(), "58e2fccefa7e3061367f1d57a4e7455a")
        ct, tag = poc.aes128_gcm_encrypt(zero_key, zero_nonce, bytes(16))
        self.assertEqual((ct.hex(), tag.hex()), ("0388dace60b6a392f328c2b971b2fe78", "ab6e47d42cec13bdf53a67b21257bddf"))
        ct, tag = poc.aes128_gcm_encrypt(
            bytes.fromhex("feffe9928665731c6d6a8f9467308308"),
            bytes.fromhex("cafebabefacedbaddecaf888"),
            bytes.fromhex(
                "d9313225f88406e5a55909c5aff5269a86a7a9531534f7da2e4c303d8a318a72"
                "1c3c0c95956809532fcf0e2449a6b525b16aedf5aa0de657ba637b39"
            ),
            aad=bytes.fromhex("feedfacedeadbeeffeedfacedeadbeefabaddad2"),
        )
        self.assertEqual(tag.hex(), "5bc94fbc3221a5db94fae95ae7121a47")

    def test_rsa_modulus_has_the_requested_size(self) -> None:
        for bits in (528, 768):
            for seed in (1, 3, 42):
                (n, _), _ = poc.generate_rsa_keypair(bits=bits, seed=seed)
                self.assertEqual(n.bit_length(), bits)

    def test_oaep_rejects_altered_length_and_out_of_range_ciphertext(self) -> None:
        pub, priv = poc.generate_rsa_keypair(bits=768, seed=42)
        ct = poc.rsa_oaep_encrypt(pub, b"key", rng_seed=b"s")
        plus_n = int.from_bytes(ct, "big") + pub[0]
        for bad in (b"\x00" + ct, ct[:-1], plus_n.to_bytes(len(ct) + 1, "big")):
            with self.assertRaises(ValueError):
                poc.rsa_oaep_decrypt(priv, bad)

    def test_oaep_failures_cannot_be_told_apart(self) -> None:
        pub, priv = poc.generate_rsa_keypair(bits=768, seed=42)
        k = len(poc.rsa_oaep_encrypt(pub, b"", rng_seed=b"s"))
        # One block with a wrong first byte, one with a right first byte and a wrong label hash
        messages = set()
        for first in (b"\x01", b"\x00"):
            block = int.from_bytes(first + b"\x55" * (k - 1), "big")
            ct = pow(block, pub[1], pub[0]).to_bytes(k, "big")
            with self.assertRaises(ValueError) as caught:
                poc.rsa_oaep_decrypt(priv, ct)
            messages.add(str(caught.exception))
        self.assertEqual(len(messages), 1)

    def test_small_primes(self) -> None:
        rng = random.Random(0)
        primes = [n for n in range(60) if poc._is_probable_prime(n, rng)]
        self.assertEqual(primes, [2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47, 53, 59])


if __name__ == "__main__":
    unittest.main()
