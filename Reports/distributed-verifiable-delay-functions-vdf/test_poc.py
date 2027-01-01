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

P = (1 << 127) - 1
Q = poc.RSA_N // P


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

    def test_eval_matches_the_phi_shortcut(self) -> None:
        phi = (P - 1) * (Q - 1)
        for t in (1, 2, 64, 1000):
            full = pow(3, pow(2, t, phi), poc.RSA_N)
            self.assertIn(poc.vdf_eval(3, t), (full, poc.RSA_N - full))

    def test_negated_output_cannot_be_proved(self) -> None:
        # -1 has order 2, so a prover can hide one sign flip unless v and -v are the same element
        n, x, t = poc.RSA_N, 987654321, 1024
        phi = (P - 1) * (Q - 1)
        for y in (pow(x, pow(2, t, phi), n), n - pow(x, pow(2, t, phi), n)):
            if y == poc.vdf_eval(x, t):
                continue
            l_prime = poc.hash_to_prime(x, y, t)
            pi = pow(x, (1 << t) // l_prime, n)
            self.assertFalse(poc.wesolowski_verify(x, y, t, pi))
            self.assertFalse(poc.wesolowski_verify(x, y, t, n - pi))

            proof, cur_x, cur_y, cur_t, flipped = [], x, y, t, False
            while cur_t > 1:
                mu = pow(cur_x, pow(2, cur_t // 2, phi), n)
                if not flipped and poc.fs_challenge(cur_x, cur_y, n - mu) % 2 == 1:
                    mu, flipped = n - mu, True
                r = poc.fs_challenge(cur_x, cur_y, mu)
                proof.append(mu)
                cur_x, cur_y = (pow(cur_x, r, n) * mu) % n, (pow(mu, r, n) * cur_y) % n
                cur_t //= 2
            self.assertTrue(flipped)
            self.assertFalse(poc.pietrzak_verify(x, y, t, proof))

    def test_shifted_output_is_refused(self) -> None:
        x, t = 5, 64
        y = poc.vdf_eval(x, t)
        self.assertFalse(poc.pietrzak_verify(x, y + poc.RSA_N, t, poc.pietrzak_prove(x, y + poc.RSA_N, t)))


if __name__ == "__main__":
    unittest.main()
