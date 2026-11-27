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


if __name__ == "__main__":
    unittest.main()
