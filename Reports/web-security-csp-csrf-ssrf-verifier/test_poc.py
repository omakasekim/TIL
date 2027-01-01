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

    def test_ssrf_blocks_every_spelling_of_internal_addresses(self) -> None:
        s = poc.SSRFValidator()
        hosts = (
            "127.1", "0177.0.0.1", "0x7f.0.0.1", "017700000001", "0x7f.1", "10.1", "0xa9fea9fe",
            "100.100.100.200", "localhost.", "app.localhost", "127.0.0.1.", "0",
        )
        for host in hosts:
            # Also when the resolver is said to return a public address for the name
            self.assertFalse(s.validate(f"http://{host}/", ["93.184.216.34"])[0], host)
        self.assertTrue(s.validate("http://0x8.8.8.8/")[0])

    def test_ssrf_number_forms_match_inet_aton(self) -> None:
        # Values returned by glibc inet_aton; None where it rejects the text
        s = poc.SSRFValidator()
        forms = {
            "1.2.3": "1.2.0.3", "1.65535": "1.0.255.255", "0x1.02.0x3.4": "1.2.3.4", "4294967295": "255.255.255.255",
            "1.2.65536": None, "256.1": None, "08.1.1.1": None, "4294967296": None, "0x": None, "1..2": None,
        }
        for text, expected in forms.items():
            got = s._parse_ip_obfuscated(text)
            self.assertEqual(None if got is None else str(got), expected, text)

    def test_ssrf_fails_closed_without_an_address(self) -> None:
        s = poc.SSRFValidator()
        self.assertFalse(s.validate("http://internal.corp.example/")[0])
        self.assertFalse(s.validate("http://internal.corp.example/", [])[0])
        self.assertFalse(s.validate("http://[::1/")[0])

    def test_csp_edge_cases_follow_the_specification(self) -> None:
        # No script-src and no default-src: scripts are not restricted at all
        self.assertTrue(poc.CSPEvaluator("img-src 'self'").allow_script(inline=True)[0])
        # Only the first of two equal directives counts
        twice = poc.CSPEvaluator("script-src 'self'; script-src 'unsafe-inline'")
        self.assertFalse(twice.allow_script(inline=True)[0])
        # 'none' beside another source is ignored
        mixed = poc.CSPEvaluator("script-src 'none' https://cdn.test")
        self.assertTrue(mixed.allow_script(inline=False, src_origin="https://cdn.test")[0])

    def test_csrf_rejects_non_ascii_token_without_crashing(self) -> None:
        v = poc.CSRFVerifier(b"secret", "https://bank.example")
        ok, reason = v.verify("POST", "s1", "t\u00f6ken", "https://bank.example")
        self.assertEqual((ok, reason), (False, "blocked_invalid_csrf_token"))


if __name__ == "__main__":
    unittest.main()
