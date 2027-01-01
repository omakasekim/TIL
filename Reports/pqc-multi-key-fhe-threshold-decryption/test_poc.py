"""Unit tests for Multi-Key FHE & Threshold Decryption PoC."""

from __future__ import annotations

import importlib.util
import random
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("phd5_mkfhe_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestMultiKeyFHE(unittest.TestCase):
    def test_four_party_homomorphic_sum_and_threshold_decryption(self) -> None:
        rng = random.Random(55)
        crs_a = [poc.center_mod(rng.randrange(poc.MOD_Q)) for _ in range(poc.RING_D)]
        parties = [poc.keygen_party(i, crs_a, rng) for i in range(4)]
        b_joint = poc.aggregate_public_keys(parties)

        msgs = [[rng.randrange(poc.PLAIN_T) for _ in range(poc.RING_D)] for _ in range(4)]
        expected = [sum(m[j] for m in msgs) % poc.PLAIN_T for j in range(poc.RING_D)]
        cts = [poc.encrypt_joint(crs_a, b_joint, m, rng) for m in msgs]
        ct_sum = cts[0]
        for ct in cts[1:]:
            ct_sum = poc.homomorphic_add(ct_sum, ct)

        shares = [poc.partial_decrypt(ct_sum, p, smudge_bound=2048, rng=rng) for p in parties]
        decoded, max_noise = poc.combine_partial_decryptions(ct_sum, shares)
        self.assertEqual(decoded, expected)
        self.assertLess(max_noise, poc.DELTA // 2)

    def test_missing_party_share_cannot_decrypt(self) -> None:
        rng = random.Random(77)
        crs_a = [poc.center_mod(rng.randrange(poc.MOD_Q)) for _ in range(poc.RING_D)]
        parties = [poc.keygen_party(i, crs_a, rng) for i in range(4)]
        b_joint = poc.aggregate_public_keys(parties)
        msg = [3] * poc.RING_D
        ct = poc.encrypt_joint(crs_a, b_joint, msg, rng)
        # Only 3 of 4 parties participate
        partial_shares = [poc.partial_decrypt(ct, p, smudge_bound=1024, rng=rng) for p in parties[:3]]
        decoded, _ = poc.combine_partial_decryptions(ct, partial_shares)
        self.assertNotEqual(decoded, msg)

    def test_too_much_smudging_noise_breaks_decryption(self) -> None:
        rows = {r["smudge_bits"]: r for r in poc.run_benchmarks()["smudge_rows"]}
        self.assertEqual(rows[16]["success_rate_pct"], 100.0)
        self.assertLess(rows[18]["success_rate_pct"], 50.0)
        self.assertGreater(rows[18]["avg_noise"], poc.DELTA // 2)


if __name__ == "__main__":
    unittest.main()
