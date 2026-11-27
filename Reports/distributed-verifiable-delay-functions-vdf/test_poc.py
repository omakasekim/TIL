"""Unit tests for Verifiable Delay Functions (Wesolowski & Pietrzak) PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd3_vdf_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestVDF(unittest.TestCase):
    def test_wesolowski_and_pietrzak_verify_and_reject_forgery(self) -> None:
        x = 987654321
        t = 1024
        y = poc.vdf_eval(x, t)
        pi_w, _ = poc.wesolowski_prove(x, y, t)
        self.assertTrue(poc.wesolowski_verify(x, y, t, pi_w))
        self.assertFalse(poc.wesolowski_verify(x, (y + 1) % poc.RSA_N, t, pi_w))

        proof_p = poc.pietrzak_prove(x, y, t)
        self.assertEqual(len(proof_p), 10)  # log2(1024)
        self.assertTrue(poc.pietrzak_verify(x, y, t, proof_p))
        self.assertFalse(poc.pietrzak_verify(x, (y + 1) % poc.RSA_N, t, proof_p))


if __name__ == "__main__":
    unittest.main()
