"""Unit tests for PhD-Y2: Post-Quantum Hash-Based Signatures (XMSS)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("pqc_xmss_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestXMSSSignatures(unittest.TestCase):
    def test_sign_verify_all_leaves_and_exhaustion(self) -> None:
        kp = poc.XMSSKeyPair(height=2, w=16)  # 4 one-time leaves
        for i in range(4):
            msg = f"message-{i}".encode()
            sig, _ = kp.sign(msg)
            self.assertEqual(sig.leaf_idx, i)
            ok, _ = kp.verify(msg, sig)
            self.assertTrue(ok)
            # Tampered message fails
            ok_bad, _ = kp.verify(msg + b"!", sig)
            self.assertFalse(ok_bad)

        # 5th signature must raise RuntimeError (stateful exhaustion protection)
        with self.assertRaises(RuntimeError):
            kp.sign(b"overflow")

    def test_tampered_wots_or_auth_path_rejected(self) -> None:
        kp = poc.XMSSKeyPair(height=3, w=4)
        msg = b"tamper-check"
        sig, _ = kp.sign(msg)
        ok, _ = kp.verify(msg, sig)
        self.assertTrue(ok)

        # Flip 1 bit in auth_path
        bad_auth = list(sig.auth_path)
        bad_auth[0] = bytes([bad_auth[0][0] ^ 1]) + bad_auth[0][1:]
        bad_sig = poc.XMSSSignature(sig.leaf_idx, sig.r_rand, sig.wots_sig, bad_auth)
        ok_bad, _ = kp.verify(msg, bad_sig)
        self.assertFalse(ok_bad)

        # Flip 1 bit in wots_sig
        bad_wots = list(sig.wots_sig)
        bad_wots[0] = bytes([bad_wots[0][0] ^ 1]) + bad_wots[0][1:]
        bad_sig2 = poc.XMSSSignature(sig.leaf_idx, sig.r_rand, bad_wots, sig.auth_path)
        ok_bad2, _ = kp.verify(msg, bad_sig2)
        self.assertFalse(ok_bad2)

    def test_signature_parts_with_extra_or_missing_bytes_rejected(self) -> None:
        for w in (4, 16):
            kp = poc.XMSSKeyPair(height=2, w=w)
            sig, _ = kp.sign(b"length-check")
            for i in range(len(sig.wots_sig)):
                longer = list(sig.wots_sig)
                longer[i] += b"x"
                self.assertFalse(kp.verify(b"length-check", poc.XMSSSignature(0, sig.r_rand, longer, sig.auth_path))[0])
            shorter = [sig.auth_path[0][:-1], *sig.auth_path[1:]]
            self.assertFalse(kp.verify(b"length-check", poc.XMSSSignature(0, sig.r_rand, sig.wots_sig, shorter))[0])

    def test_hash_counts_match_the_closed_form(self) -> None:
        for height, w, chains in ((2, 16, 35), (3, 4, 68)):
            per_leaf = chains + 3 * chains * (w - 1) + 4 * (chains - 1)
            leaves = 1 << height
            self.assertEqual(poc.XMSSKeyPair(height=height, w=w).keygen_hashes, leaves * per_leaf + 4 * (leaves - 1))


if __name__ == "__main__":
    unittest.main()
