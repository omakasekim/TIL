"""Unit tests for MEV-Resistant Threshold-Encrypted Mempool PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

_SPEC = importlib.util.spec_from_file_location("phd5_mev_threshold_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestThresholdEncryptedMempool(unittest.TestCase):
    def test_threshold_reconstruction_and_byzantine_share_rejection(self) -> None:
        c = poc.ThresholdCommittee.setup(t=4, n=7, seed=99)
        # Fewer than t shares must fail
        with self.assertRaises(ValueError):
            c.reconstruct_epoch_key(c.shares[:3])

        # Corrupted Byzantine share is rejected; remaining 4 valid shares still succeed
        bad_share = (c.shares[0][0], (c.shares[0][1] + 12345) % poc.PRIME)
        mixed = [bad_share] + c.shares[1:5]
        self.assertFalse(c.verify_share(*bad_share))
        recovered = c.reconstruct_epoch_key(mixed)
        self.assertEqual(recovered, c.epoch_secret)

    def test_encrypted_mempool_eliminates_sandwich_mev(self) -> None:
        plain = poc.simulate_block_mev(slippage_bps=200, encrypted=False, num_swaps=15)
        enc = poc.simulate_block_mev(slippage_bps=200, encrypted=True, num_swaps=15)
        self.assertGreater(plain["mev_extracted_usdc"], 1000.0)
        self.assertEqual(enc["mev_extracted_usdc"], 0.0)
        self.assertEqual(enc["victim_loss_usdc"], 0.0)

    def test_repeated_share_does_not_count_towards_the_threshold(self) -> None:
        c = poc.ThresholdCommittee.setup(t=4, n=7, seed=99)
        s = c.shares
        with self.assertRaises(ValueError):
            c.reconstruct_epoch_key([s[0], s[0], s[1], s[2]])
        self.assertEqual(c.reconstruct_epoch_key([s[0], s[0], s[1], s[2], s[3]]), c.epoch_secret)

    def test_zero_mev_comes_from_the_ciphertext_not_from_the_mode(self) -> None:
        # With a cipher that hides nothing, the "encrypted" mempool must leak the same MEV
        plain = poc.simulate_block_mev(slippage_bps=200, encrypted=False, num_swaps=15)
        with mock.patch.object(poc, "encrypt_tx", lambda payload, epoch_key, nonce: payload):
            leaky = poc.simulate_block_mev(slippage_bps=200, encrypted=True, num_swaps=15)
        self.assertEqual(leaky, plain)


if __name__ == "__main__":
    unittest.main()
