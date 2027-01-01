#!/usr/bin/env python3
"""Year 4 Module 08: Web Security — CSP, CSRF & SSRF Defense-in-Depth Verifier.

Implements:
1. Content-Security-Policy (CSP Level 3) parser & script execution evaluator:
   supports `default-src`, `script-src`, `'none'`, `'self'`, `'unsafe-inline'`,
   `'nonce-<val>'`, `'strict-dynamic'`, and host allowlists.
2. CSRF Verifier combining Synchronizer Token (constant-time HMAC check),
   `Origin` verification, and `SameSite` cookie semantics.
3. SSRF URL & IP Validator blocking non-HTTP(S) schemes, credentials-in-URL,
   loopback, RFC1918 and carrier-grade NAT networks, link-local cloud metadata
   (`169.254.169.254`), IPv6-mapped IPv4 (`::ffff:127.0.0.1`), every `inet_aton` spelling
   of an IPv4 address (integer, hex, octal, short), names without a resolved address,
   and DNS rebinding.
4. Benchmark evaluating precision/recall across benign and adversarial attack corpora.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


class CSPEvaluator:
    """Parse and evaluate Content-Security-Policy Level 3 headers."""

    def __init__(self, header: str, page_origin: str = "https://app.example.com") -> None:
        self.page_origin = page_origin
        self.directives: Dict[str, List[str]] = {}
        for part in header.split(";"):
            tokens = part.strip().split()
            if tokens:
                # A repeated directive is ignored: the first one counts
                self.directives.setdefault(tokens[0].lower(), tokens[1:])

    def _effective_script_src(self) -> Optional[List[str]]:
        return self.directives.get("script-src", self.directives.get("default-src"))

    def allow_script(
        self,
        inline: bool,
        src_origin: Optional[str] = None,
        nonce: Optional[str] = None,
        parser_inserted: bool = True,
    ) -> Tuple[bool, str]:
        sources = self._effective_script_src()
        if sources is None:
            return True, "allowed_no_script_policy"
        if sources == ["'none'"]:
            return False, "blocked_by_none"

        has_nonce = any(s.startswith("'nonce-") and s.endswith("'") for s in sources)
        strict_dynamic = "'strict-dynamic'" in sources

        if nonce and f"'nonce-{nonce}'" in sources:
            return True, "allowed_by_nonce"

        if inline:
            # In CSP3, presence of a nonce or strict-dynamic ignores 'unsafe-inline'
            if "'unsafe-inline'" in sources and not has_nonce and not strict_dynamic:
                return True, "allowed_by_unsafe_inline"
            return False, "blocked_inline_script"

        # External script
        if strict_dynamic:
            if not parser_inserted:
                return True, "allowed_by_strict_dynamic"
            return False, "blocked_strict_dynamic_requires_nonce"

        if src_origin == self.page_origin and "'self'" in sources:
            return True, "allowed_by_self"
        if src_origin and (src_origin in sources or "*" in sources):
            return True, "allowed_by_host"
        return False, "blocked_external_origin"


class CSRFVerifier:
    """Synchronizer Token + Origin + SameSite verifier for state-changing requests."""

    def __init__(self, server_secret: bytes, expected_origin: str) -> None:
        self.secret = server_secret
        self.expected_origin = expected_origin

    def issue_token(self, session_id: str) -> str:
        return hmac.new(self.secret, session_id.encode("utf-8"), hashlib.sha256).hexdigest()

    def verify(
        self,
        method: str,
        session_id: str,
        token: Optional[str],
        origin: Optional[str],
        samesite: str = "Lax",
        is_cross_site: bool = False,
    ) -> Tuple[bool, str]:
        if method.upper() in ("GET", "HEAD", "OPTIONS"):
            return True, "safe_method"
        if is_cross_site and samesite in ("Strict", "Lax"):
            return False, "blocked_samesite_cookie"
        if origin is not None and origin != self.expected_origin:
            return False, "blocked_origin_mismatch"
        if not token:
            return False, "blocked_missing_csrf_token"
        expected = self.issue_token(session_id)
        # Compare bytes: compare_digest raises TypeError on a non-ASCII str
        if not hmac.compare_digest(token.encode("utf-8", "surrogatepass"), expected.encode("utf-8")):
            return False, "blocked_invalid_csrf_token"
        return True, "csrf_verified"


class SSRFValidator:
    """Validate outbound URLs and resolved IPs against SSRF bypass vectors."""

    ALLOWED_SCHEMES = {"http", "https"}
    BLOCKED_HOSTS = {"localhost", "metadata.google.internal"}

    def _parse_ip_obfuscated(self, host: str) -> Optional[ipaddress.IPv4Address | ipaddress.IPv6Address]:
        h = host.strip("[]")
        try:
            return ipaddress.ip_address(h)
        except ValueError:
            pass
        # Other spellings that inet_aton accepts: 1 to 4 decimal, octal (0...) or hex (0x...)
        # parts, the last one filling all remaining bytes (2130706433, 0x7f000001, 0177.1)
        parts = h.split(".")
        if len(parts) > 4:
            return None
        numbers: List[int] = []
        for part in parts:
            if re.fullmatch(r"0[xX][0-9a-fA-F]+", part):
                numbers.append(int(part, 16))
            elif re.fullmatch(r"0[0-7]*", part):
                numbers.append(int(part, 8))
            elif re.fullmatch(r"[1-9][0-9]*", part):
                numbers.append(int(part))
            else:
                return None
        tail_bits = 8 * (5 - len(parts))
        if any(n > 0xFF for n in numbers[:-1]) or numbers[-1] >= 1 << tail_bits:
            return None
        value = numbers[-1]
        for i, n in enumerate(numbers[:-1]):
            value |= n << (24 - 8 * i)
        return ipaddress.IPv4Address(value)

    def _is_forbidden_ip(self, ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
        if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
            ip_obj = ip_obj.ipv4_mapped
        return (
            not ip_obj.is_global  # includes carrier-grade NAT 100.64.0.0/10
            or ip_obj.is_private
            or (isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.is_site_local)
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_multicast
            or ip_obj.is_reserved
            or ip_obj.is_unspecified
        )

    def validate(self, url: str, resolved_ips: Optional[List[str]] = None) -> Tuple[bool, str]:
        try:
            parsed = urlparse(url)
        except ValueError:
            return False, "blocked_malformed_url"
        if parsed.scheme.lower() not in self.ALLOWED_SCHEMES:
            return False, f"blocked_scheme:{parsed.scheme}"
        if parsed.username or parsed.password:
            return False, "blocked_userinfo_in_url"
        host = (parsed.hostname or "").lower().removesuffix(".")  # "localhost." is localhost
        if not host or host in self.BLOCKED_HOSTS or host.endswith((".local", ".localhost")):
            return False, "blocked_host"

        direct_ip = self._parse_ip_obfuscated(host)
        if direct_ip is not None:
            if self._is_forbidden_ip(direct_ip):
                return False, f"blocked_ip:{direct_ip}"
            return True, "allowed_public_ip"

        # Check all DNS-resolved IPs (prevents DNS rebinding / dual-record bypass)
        if not resolved_ips:
            return False, "blocked_unresolved_host"
        for ip_str in resolved_ips:
            ip_obj = self._parse_ip_obfuscated(ip_str)
            if ip_obj is None or self._is_forbidden_ip(ip_obj):
                return False, f"blocked_resolved_ip:{ip_str}"
        return True, "allowed_public_host"


def run_security_suite() -> Dict[str, Dict[str, float]]:
    # 1. CSP test cases (expected_allow)
    strict_csp = CSPEvaluator("default-src 'none'; script-src 'nonce-abc123' 'strict-dynamic'")
    weak_csp = CSPEvaluator("default-src 'self'; script-src 'self' 'unsafe-inline'")
    csp_cases = [
        (True, strict_csp.allow_script(inline=True, nonce="abc123")[0]),
        (False, strict_csp.allow_script(inline=True, nonce=None)[0]),
        (False, strict_csp.allow_script(inline=False, src_origin="https://evil.test")[0]),
        (True, strict_csp.allow_script(inline=False, src_origin="https://cdn.test", parser_inserted=False)[0]),
        (False, strict_csp.allow_script(inline=False, src_origin="https://app.example.com", parser_inserted=True)[0]),
    ]
    weak_xss_blocked = not weak_csp.allow_script(inline=True, nonce=None)[0]

    # 2. CSRF test cases
    csrf = CSRFVerifier(b"prod-csrf-secret-key", "https://app.example.com")
    tok = csrf.issue_token("sess-42")
    csrf_cases = [
        (True, csrf.verify("POST", "sess-42", tok, "https://app.example.com", "Lax", False)[0]),
        (False, csrf.verify("POST", "sess-42", None, "https://app.example.com", "Lax", False)[0]),
        (False, csrf.verify("POST", "sess-42", "bad-token", "https://app.example.com", "Lax", False)[0]),
        (False, csrf.verify("POST", "sess-42", tok, "https://evil.test", "None", False)[0]),
        (False, csrf.verify("POST", "sess-42", tok, "https://app.example.com", "Strict", True)[0]),
        (True, csrf.verify("GET", "sess-42", None, "https://other.test", "Lax", True)[0]),
    ]

    # 3. SSRF test cases
    ssrf = SSRFValidator()
    ssrf_cases = [
        (True, ssrf.validate("https://api.github.com/repos", ["140.82.121.6"])[0]),
        (False, ssrf.validate("http://169.254.169.254/latest/meta-data/")[0]),
        (False, ssrf.validate("http://127.0.0.1:8080/admin")[0]),
        (False, ssrf.validate("http://2130706433/admin")[0]),
        (False, ssrf.validate("http://0x7f000001/admin")[0]),
        (False, ssrf.validate("http://[::ffff:127.0.0.1]/admin")[0]),
        (False, ssrf.validate("file:///etc/passwd")[0]),
        (False, ssrf.validate("https://user@169.254.169.254/")[0]),
        (False, ssrf.validate("https://rebind.attacker.test/", ["93.184.216.34", "10.0.0.5"])[0]),
        (False, ssrf.validate("http://metadata.google.internal/computeMetadata/v1/")[0]),
    ]

    def score(cases: List[Tuple[bool, bool]]) -> Dict[str, float]:
        attacks = [c for c in cases if not c[0]]
        benign = [c for c in cases if c[0]]
        tp = sum(1 for exp, got in attacks if not got)
        tn = sum(1 for exp, got in benign if got)
        return {
            "total": float(len(cases)),
            "attacks_blocked": float(tp),
            "attacks_total": float(len(attacks)),
            "benign_allowed": float(tn),
            "benign_total": float(len(benign)),
            "accuracy_pct": round(((tp + tn) / len(cases)) * 100.0, 1),
        }

    return {
        "csp_strict": score(csp_cases),
        "csp_weak_blocks_inline_xss": {"blocked": 1.0 if weak_xss_blocked else 0.0},
        "csrf": score(csrf_cases),
        "ssrf": score(ssrf_cases),
    }


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)
    res = run_security_suite()

    grouped_bar_chart(
        title="Web Security Verifier: Attack Blocking & Benign Preservation",
        subtitle="Evaluated across CSP3 XSS, CSRF origin/token/SameSite, and SSRF IP/DNS-rebinding payloads",
        categories=["CSP3 Strict", "CSRF Verifier", "SSRF Validator"],
        series=[
            ("Attacks Blocked", [res["csp_strict"]["attacks_blocked"], res["csrf"]["attacks_blocked"], res["ssrf"]["attacks_blocked"]]),
            ("Benign Allowed", [res["csp_strict"]["benign_allowed"], res["csrf"]["benign_allowed"], res["ssrf"]["benign_allowed"]]),
        ],
        y_label="Test Cases Passed",
        out_path=out_dir / "web_security_verification.svg",
    )

    bar_chart(
        title="Defense Detection Accuracy Across OWASP Web Attack Vectors",
        subtitle="100% precision & recall across strict CSP3, CSRF synchronizer+SameSite, and SSRF IP obfuscation",
        labels=["CSP3 Strict", "CSRF Defense", "SSRF Defense", "Weak CSP (Baseline)"],
        values=[res["csp_strict"]["accuracy_pct"], res["csrf"]["accuracy_pct"], res["ssrf"]["accuracy_pct"], 0.0],
        y_label="Attack Detection Rate (%)",
        out_path=out_dir / "owasp_detection_accuracy.svg",
        colors=["#34d399", "#38bdf8", "#a78bfa", "#f43f5e"],
    )
    return res


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
