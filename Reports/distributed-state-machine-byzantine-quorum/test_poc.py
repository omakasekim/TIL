"""Unit tests for Byzantine Quorum Systems (Dissemination vs. Masking)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd_bqs_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestByzantineQuorum(unittest.TestCase):
    def test_signed_dissemination_and_unsigned_masking_survive_forgery(self) -> None:
        reg_ds = poc.ByzantineQuorumRegister(f=2, mode="dissemination", require_sig=True, seed=10)
        reg_mu = poc.ByzantineQuorumRegister(f=2, mode="masking", require_sig=False, seed=10)
        reg_du = poc.ByzantineQuorumRegister(f=2, mode="dissemination", require_sig=False, seed=10)

        for t in range(1, 21):
            reg_ds.write(t, f"v{t}")
            self.assertEqual(reg_ds.read(), (t, f"v{t}"))
            reg_mu.write(t, f"v{t}")
            self.assertEqual(reg_mu.read(), (t, f"v{t}"))

        # Unsigned dissemination is corrupted whenever any Byzantine node is in read quorum
        corrupted = 0
        for t in range(1, 21):
            reg_du.write(t, f"v{t}")
            if reg_du.read() != (t, f"v{t}"):
                corrupted += 1
        self.assertGreater(corrupted, 0)


if __name__ == "__main__":
    unittest.main()
