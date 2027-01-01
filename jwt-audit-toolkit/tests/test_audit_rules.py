import contextlib
import hashlib
import hmac
import io
import json
import time
import unittest

from jwt_audit.auditor import JWTAuditor
from jwt_audit.cli import main as cli_main

STRONG = b"k" * 31 + b"!"

# RFC 7515 appendix A.1: token and key.
RFC_TOKEN = (
    "eyJ0eXAiOiJKV1QiLA0KICJhbGciOiJIUzI1NiJ9."
    "eyJpc3MiOiJqb2UiLA0KICJleHAiOjEzMDA4MTkzODAsDQogImh0dHA6Ly9leGFt"
    "cGxlLmNvbS9pc19yb290Ijp0cnVlfQ."
    "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk")
RFC_KEY = "AyM1SysPpbyDfgZld3umj1qzKObwVMkoqQ-EstJQLr_T-1qS0gZH75aKtMN3Yj0iPS4hcgUuTwjAzZr1Z9CAow"
# The widely copied example token, signed with "your-256-bit-secret".
EXAMPLE_TOKEN = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9."
    "eyJzdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6IkpvaG4gRG9lIiwiaWF0IjoxNTE2MjM5MDIyfQ."
    "SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c")


def make(header, payload, secret=STRONG):
    head = JWTAuditor.b64_encode(json.dumps(header).encode())
    body = JWTAuditor.b64_encode(json.dumps(payload).encode())
    sig = hmac.new(secret, f"{head}.{body}".encode(), hashlib.sha256).digest()
    return f"{head}.{body}.{JWTAuditor.b64_encode(sig)}"


def titles(token):
    return [f.title for f in JWTAuditor.inspect(token).findings]


def run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli_main(list(argv))
    return code, out.getvalue(), err.getvalue()


class TestDecoding(unittest.TestCase):
    def test_rfc7515_vector(self):
        key = JWTAuditor.b64_decode(RFC_KEY)
        self.assertTrue(JWTAuditor.verify_hmac(RFC_TOKEN, key))
        self.assertFalse(JWTAuditor.verify_hmac(RFC_TOKEN, key[:-1]))
        self.assertTrue(JWTAuditor.inspect(RFC_TOKEN).is_expired)

    def test_stray_characters_are_rejected(self):
        cut = RFC_TOKEN.rindex(".") + 5
        key = JWTAuditor.b64_decode(RFC_KEY)
        for junk in ("!", "*", "\n", " ", "+", "=", "é"):
            with self.subTest(junk=junk):
                with self.assertRaises(ValueError):
                    JWTAuditor.verify_hmac(RFC_TOKEN[:cut] + junk + RFC_TOKEN[cut:], key)
        with self.assertRaises(ValueError):
            JWTAuditor.inspect(RFC_TOKEN + "=")

    def test_segments_must_be_json_objects(self):
        enc = JWTAuditor.b64_encode
        for header in (b"[1]", b'"x"', b"{", b"\xff", b"[" * 100_000):
            with self.subTest(header=header[:5]):
                with self.assertRaises(ValueError):
                    JWTAuditor.inspect(f"{enc(header)}.{enc(b'{}')}.")


class TestFindings(unittest.TestCase):
    def test_clean_token_has_no_findings(self):
        now = time.time()
        self.assertEqual(titles(make({"alg": "HS256"}, {"exp": now + 60, "nbf": now - 60, "iat": now - 60})), [])

    def test_guessable_secret(self):
        self.assertIn("Guessable HMAC Secret", titles(EXAMPLE_TOKEN))
        self.assertIn("Guessable HMAC Secret", titles(make({"alg": "HS256"}, {}, b"secret")))

    def test_missing_and_short_signature(self):
        token = make({"alg": "HS256"}, {"sub": "x"})
        unsigned = token[:token.rindex(".") + 1]
        self.assertEqual(titles(unsigned), ["Missing Signature"])
        self.assertEqual(titles(token[:-8]), ["Wrong Signature Length"])

    def test_algorithm_header(self):
        for header in ({"typ": "JWT"}, {"alg": ["HS256"]}, {"alg": None}):
            with self.subTest(header=header):
                token = make(header, {})
                self.assertIn("Missing or Malformed alg Header", titles(token))
                self.assertFalse(JWTAuditor.verify_hmac(token, STRONG))
        self.assertIn("Weak Signature Algorithm (RS1)", titles(make({"alg": "RS1"}, {})))

    def test_malformed_dates_are_reported(self):
        for claim in ("exp", "nbf", "iat"):
            for value in (None, "soon", float("nan"), float("inf"), True, [], 10 ** 400):
                with self.subTest(claim=claim, value=str(value)[:8]):
                    self.assertEqual(titles(make({"alg": "HS256"}, {claim: value})),
                                     [f"Malformed {claim} Claim"])
        old = JWTAuditor.inspect(make({"alg": "HS256"}, {"exp": "100"}))
        self.assertTrue(old.is_expired)

    def test_future_iat_and_nbf(self):
        later = time.time() + 3600
        self.assertEqual(titles(make({"alg": "HS256"}, {"iat": later})), ["Token Issued in the Future"])
        self.assertEqual(titles(make({"alg": "HS256"}, {"nbf": later})), ["Token Not Yet Valid"])
        skewed = JWTAuditor.inspect(make({"alg": "HS256"}, {"iat": later, "nbf": later}), clock_skew_sec=7200)
        self.assertEqual(skewed.findings, [])


class TestCli(unittest.TestCase):
    def test_findings_are_printed(self):
        code, out, _ = run_cli(EXAMPLE_TOKEN)
        self.assertEqual(code, 0)
        self.assertIn("Expired: False", out)
        self.assertIn("[CRITICAL] Guessable HMAC Secret", out)

    def test_malformed_token(self):
        for token in ("abc", "a.b.c", "!!.e30.", ""):
            with self.subTest(token=token):
                code, out, err = run_cli(token)
                self.assertEqual((code, out), (2, ""))
                self.assertTrue(err.startswith("error: "))


if __name__ == "__main__":
    unittest.main()
