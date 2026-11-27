"""Unit tests for Year 4 Module 08: Web Security (CSP, CSRF, SSRF)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("y4_08_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestWebSecurityVerifier(unittest.TestCase):
    def test_csp3_strict_dynamic_blocks_inline_without_nonce(self) -> None:
        csp = poc.CSPEvaluator("default-src 'none'; script-src 'nonce-xyz' 'unsafe-inline' 'strict-dynamic'")
        self.assertFalse(csp.allow_script(inline=True, nonce=None)[0])
        self.assertTrue(csp.allow_script(inline=True, nonce="xyz")[0])

    def test_csrf_enforces_token_origin_and_samesite(self) -> None:
        v = poc.CSRFVerifier(b"secret", "https://bank.example")
        tok = v.issue_token("s1")
        self.assertTrue(v.verify("POST", "s1", tok, "https://bank.example", "Lax", False)[0])
        self.assertFalse(v.verify("POST", "s1", tok, "https://attacker.example", "Lax", False)[0])
        self.assertFalse(v.verify("POST", "s1", "forged", "https://bank.example", "Lax", False)[0])

    def test_ssrf_blocks_obfuscated_and_rebound_internal_ips(self) -> None:
        s = poc.SSRFValidator()
        self.assertFalse(s.validate("http://2130706433/")[0])
        self.assertFalse(s.validate("http://[::ffff:169.254.169.254]/")[0])
        self.assertFalse(s.validate("https://rebind.test/", ["8.8.8.8", "192.168.1.1"])[0])
        self.assertTrue(s.validate("https://example.org/data", ["93.184.216.34"])[0])


if __name__ == "__main__":
    unittest.main()
