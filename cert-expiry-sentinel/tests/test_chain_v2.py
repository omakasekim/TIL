import base64
import contextlib
import datetime
import io
import json
import os
import random
import shutil
import socket
import ssl
import subprocess
import tempfile
import threading
import unittest

from cert_sentinel.asn1 import ASN1Parser, ASN1Tag, parse_certificate
from cert_sentinel.checker import (CertificateChecker, hostname_matches, load_certificates,
                                   validate_chain)
from cert_sentinel.cli import main as cli_main, parse_target
from cert_sentinel.crypto import CURVES, verify_ecdsa, verify_rsa_pkcs1v15, verify_signature

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
UTC = datetime.timezone.utc
NOW = datetime.datetime(2027, 1, 1, tzinfo=UTC)
OPENSSL = shutil.which("openssl")


def fixture(name):
    with open(os.path.join(FIXTURES, name), "rb") as fh:
        return fh.read()


def chain(name):
    return load_certificates(fixture(name))


def parsed(name):
    return [parse_certificate(d) for d in chain(name)]


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli_main(argv)
    return code, out.getvalue(), err.getvalue()


class TestAsn1Hardening(unittest.TestCase):
    def test_oid_edge_cases(self):
        self.assertEqual(ASN1Parser.decode_oid(bytes([0x88, 0x37, 0x03])), "2.999.3")
        self.assertEqual(ASN1Parser.decode_oid(bytes([0x2A, 0x86, 0x48, 0x86, 0xF7, 0x0D])),
                         "1.2.840.113549")
        for bad in (bytes([0x55, 0x86]), bytes([0x80, 0x01]), bytes([0x55, 0x80, 0x01])):
            with self.assertRaises(ValueError):
                ASN1Parser.decode_oid(bad)

    def test_time_validation(self):
        gen = ASN1Parser.decode_time(b"20291231235959.123Z", ASN1Tag.GENERALIZED_TIME)
        self.assertEqual(gen, datetime.datetime(2029, 12, 31, 23, 59, 59, tzinfo=UTC))
        self.assertEqual(ASN1Parser.decode_time(b"500101000000Z", ASN1Tag.UTC_TIME).year, 1950)
        for raw, tag in [(b"26102912000Z", ASN1Tag.UTC_TIME), (b"261329120000Z", ASN1Tag.UTC_TIME),
                         (b"2610291200xxZ", ASN1Tag.UTC_TIME), (b"\xff" * 13, ASN1Tag.UTC_TIME),
                         (b"20260230000000Z", ASN1Tag.GENERALIZED_TIME), (b"", ASN1Tag.UTC_TIME),
                         (b"261029120000Z", ASN1Tag.INTEGER)]:
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    ASN1Parser.decode_time(raw, tag)

    def test_length_and_tag_limits(self):
        with self.assertRaises(ValueError):
            ASN1Parser.parse_length(b"\x85\x01\x00\x00\x00\x00", 0)
        with self.assertRaises(ValueError):
            ASN1Parser.parse_length(b"", 0)
        with self.assertRaises(ValueError):
            ASN1Parser.parse_tlv(b"\x1f\x81\x00\x00", 0)
        with self.assertRaises(ValueError):
            ASN1Parser.parse_tlv(b"\x30\x05\x00", 0)

    def test_ipv6_san(self):
        ip6 = bytes.fromhex("20010db8000000000000000000000001")
        seq = bytes([0x30, 18, 0x87, 16]) + ip6
        self.assertEqual(ASN1Parser.parse_san_extension(seq), ["2001:db8::1"])

    def test_fuzzed_certificates_only_raise_value_error(self):
        rng = random.Random(1121)
        der = chain("rsa_chain.pem")[0]
        checker = CertificateChecker()
        for i in range(400):
            blob = bytearray(der)
            mode = i % 4
            if mode == 0:
                for _ in range(rng.randint(1, 4)):
                    blob[rng.randrange(len(blob))] = rng.getrandbits(8)
            elif mode == 1:
                blob = blob[:rng.randrange(len(blob))]
            elif mode == 2:
                pos = rng.randrange(len(blob))
                blob[pos:pos] = bytes(rng.getrandbits(8) for _ in range(rng.randint(1, 8)))
            else:
                blob = bytearray(rng.getrandbits(8) for _ in range(rng.randint(0, 64)))
            try:
                parse_certificate(bytes(blob))
            except ValueError:
                pass
            info = checker.parse_der_cert(bytes(blob), chain=[bytes(blob)], now=NOW)
            self.assertTrue(info.error is None or info.error.startswith("ASN.1 parse error"))


class TestParsing(unittest.TestCase):
    def test_rsa_leaf_fields(self):
        leaf, inter, root = parsed("rsa_chain.pem")
        self.assertEqual(leaf.version, 3)
        self.assertEqual(leaf.common_name, "leaf.example.test")
        self.assertEqual(leaf.subject["O"], "Sentinel Test")
        self.assertEqual(leaf.issuer["CN"], "Sentinel RSA Intermediate")
        self.assertEqual(leaf.san_list, ["leaf.example.test", "*.wild.example.test",
                                         "192.0.2.10", "2001:db8::1"])
        self.assertEqual(leaf.not_before, datetime.datetime(2026, 1, 1, tzinfo=UTC))
        self.assertEqual(leaf.not_after, datetime.datetime(2040, 1, 1, tzinfo=UTC))
        self.assertFalse(leaf.is_ca)
        self.assertTrue(inter.is_ca)
        self.assertEqual(inter.path_length, 0)
        self.assertTrue(root.self_issued)
        self.assertEqual(leaf.public_key["bits"], 2048)
        self.assertEqual(leaf.signature_algorithm_name, "sha256WithRSAEncryption")
        self.assertTrue(leaf.extensions["2.5.29.19"])  # basicConstraints is critical

    def test_der_file_matches_pem(self):
        self.assertEqual(load_certificates(fixture("leaf.der")), [chain("rsa_chain.pem")[0]])

    def test_legacy_parse_der_cert_contract(self):
        info = CertificateChecker().parse_der_cert(fixture("leaf.der"), now=NOW)
        self.assertIsNone(info.error)
        self.assertEqual(info.common_name, "leaf.example.test")
        self.assertEqual(info.organization, "Sentinel Test")
        self.assertEqual(info.chain, [])  # no chain given, no chain checks
        bad = CertificateChecker().parse_der_cert(b"\x30\x03\x02\x01")
        self.assertTrue(bad.is_expired)
        self.assertTrue(bad.error.startswith("ASN.1 parse error"))


class TestChainValidation(unittest.TestCase):
    def test_valid_rsa_chain(self):
        links, issues = validate_chain(parsed("rsa_chain.pem"), NOW)
        self.assertEqual(issues, [])
        self.assertEqual([l.signature_valid for l in links], [True, True, True])

    def test_valid_ecdsa_chain_mixed_curves(self):
        leaf, root = parsed("ec_chain.pem")
        self.assertEqual(leaf.public_key["curve"], "P-256")
        self.assertEqual(root.public_key["curve"], "P-384")
        links, issues = validate_chain([leaf, root], NOW)
        self.assertEqual(issues, [])
        self.assertEqual(links[0].signature_algorithm, "ecdsa-with-SHA384")
        self.assertTrue(links[0].signature_valid and links[1].signature_valid)

    def test_tampered_signature_and_tbs(self):
        ders = chain("rsa_chain.pem")
        sig_flip = bytearray(ders[0])
        sig_flip[-5] ^= 0x01
        tbs_flip = ders[0].replace(b"leaf.example.test", b"leaf.example.tesu")
        for der in (bytes(sig_flip), tbs_flip):
            links, issues = validate_chain([parse_certificate(der)] + parsed("rsa_chain.pem")[1:], NOW)
            self.assertFalse(links[0].signature_valid)
            self.assertTrue(any("invalid signature" in i for i in issues))
        ec = chain("ec_chain.pem")
        ec_flip = ec[0].replace(b"ec.example.test", b"ec.example.tesu")
        leaf = parse_certificate(ec_flip)
        self.assertFalse(verify_signature(leaf, parse_certificate(ec[1])))

    def test_expired_chain(self):
        links, issues = validate_chain(parsed("expired_chain.pem"), NOW)
        self.assertTrue(any("expired on 2025-06-01" in i for i in issues))
        info = CertificateChecker().parse_der_cert(chain("expired_chain.pem")[0],
                                                    chain=chain("expired_chain.pem"), now=NOW)
        self.assertEqual(info.status(), "EXPIRED")

    def test_non_ca_issuer_and_path_length(self):
        _, issues = validate_chain(parsed("non_ca_issuer.pem"), NOW)
        self.assertTrue(any("not a CA" in i for i in issues))
        _, issues = validate_chain(parsed("pathlen_chain.pem"), NOW)
        self.assertTrue(any("path length limit of 0" in i for i in issues))

    def test_broken_linkage(self):
        leaf, _, root = parsed("rsa_chain.pem")
        links, issues = validate_chain([leaf, root], NOW)
        self.assertIn("was not issued by the next certificate", issues[0])
        self.assertIsNone(links[0].signature_valid)

    def test_chain_expiry_drives_warning(self):
        ders = chain("rsa_chain.pem")
        when = datetime.datetime(2039, 12, 15, tzinfo=UTC)
        info = CertificateChecker().parse_der_cert(ders[0], chain=ders, now=when)
        self.assertEqual(info.chain_not_after, datetime.datetime(2040, 1, 1, tzinfo=UTC))
        self.assertEqual(info.status(warn_days=30), "WARN")
        self.assertEqual(info.status(warn_days=5), "OK")

    @unittest.skipUnless(OPENSSL, "openssl not installed")
    def test_differential_against_openssl_verify(self):
        attime = str(int(NOW.timestamp()))
        for name in ("rsa_chain.pem", "ec_chain.pem", "expired_chain.pem",
                     "non_ca_issuer.pem", "pathlen_chain.pem"):
            ders = chain(name)
            with tempfile.TemporaryDirectory() as d:
                def write(fname, items):
                    path = os.path.join(d, fname)
                    with open(path, "w") as fh:
                        for der in items:
                            fh.write(ssl.DER_cert_to_PEM_cert(der))
                    return path
                cmd = [OPENSSL, "verify", "-attime", attime, "-CAfile", write("root.pem", ders[-1:])]
                if len(ders) > 2:
                    cmd += ["-untrusted", write("mid.pem", ders[1:-1])]
                cmd.append(write("leaf.pem", ders[:1]))
                ok = subprocess.run(cmd, capture_output=True).returncode == 0
            _, issues = validate_chain([parse_certificate(d) for d in ders], NOW)
            with self.subTest(fixture=name):
                self.assertEqual(ok, issues == [], issues)


class TestCrypto(unittest.TestCase):
    def test_rsa_rejects_malformed_signatures(self):
        leaf, inter, _ = parsed("rsa_chain.pem")
        n, e = inter.public_key["n"], inter.public_key["e"]
        self.assertTrue(verify_rsa_pkcs1v15(n, e, "sha256", leaf.tbs_raw, leaf.signature))
        self.assertFalse(verify_rsa_pkcs1v15(n, e, "sha384", leaf.tbs_raw, leaf.signature))
        self.assertFalse(verify_rsa_pkcs1v15(n, e, "md5", leaf.tbs_raw, leaf.signature))
        self.assertFalse(verify_rsa_pkcs1v15(n, e, "sha256", leaf.tbs_raw, leaf.signature[1:]))
        too_big = (n + 1).to_bytes(256, "big")
        self.assertFalse(verify_rsa_pkcs1v15(n, e, "sha256", leaf.tbs_raw, too_big))

    def test_ecdsa_rejects_out_of_range_values(self):
        leaf, root = parsed("ec_chain.pem")
        curve = CURVES["P-384"]
        point = root.public_key["point"]

        def sig(r, s):
            def integer(v):
                raw = v.to_bytes((v.bit_length() + 8) // 8 or 1, "big")
                return bytes([0x02, len(raw)]) + raw
            body = integer(r) + integer(s)
            return bytes([0x30, len(body)]) + body
        self.assertTrue(verify_ecdsa(curve, point, "sha384", leaf.tbs_raw, leaf.signature))
        for r, s in [(0, 1), (1, 0), (curve.n, 1), (1, curve.n)]:
            self.assertFalse(verify_ecdsa(curve, point, "sha384", leaf.tbs_raw, sig(r, s)))
        self.assertFalse(verify_ecdsa(curve, point, "sha384", leaf.tbs_raw, leaf.signature + b"\x00"))
        off_curve = bytearray(point)
        off_curve[-1] ^= 1
        self.assertFalse(verify_ecdsa(curve, bytes(off_curve), "sha384", leaf.tbs_raw, leaf.signature))
        self.assertFalse(verify_ecdsa(curve, b"\x02" + point[1:49], "sha384", leaf.tbs_raw,
                                      leaf.signature))

    def test_curve_constants(self):
        for curve in CURVES.values():
            self.assertTrue(curve.on_curve(curve.g))
            self.assertIsNone(curve.double_mul(curve.n, 0, curve.g))

    def test_algorithm_key_mismatch(self):
        rsa_leaf = parsed("rsa_chain.pem")[0]
        ec_root = parsed("ec_chain.pem")[1]
        self.assertFalse(verify_signature(rsa_leaf, ec_root))


class TestHostnames(unittest.TestCase):
    SANS = ["leaf.example.test", "*.wild.example.test", "192.0.2.10", "2001:db8::1"]

    def test_matching_rules(self):
        cases = {
            "leaf.example.test": True, "LEAF.Example.Test.": True,
            "a.wild.example.test": True, "wild.example.test": False,
            "a.b.wild.example.test": False, "other.example.test": False,
            "192.0.2.10": True, "192.0.2.11": False, "2001:db8:0::1": True,
            "[2001:db8::1]": True,
        }
        for host, expected in cases.items():
            with self.subTest(host=host):
                self.assertEqual(hostname_matches(host, self.SANS), expected)

    def test_wildcard_restrictions_and_cn_fallback(self):
        self.assertFalse(hostname_matches("example.com", ["*.com"]))
        self.assertFalse(hostname_matches("a.example.com", ["a*.example.com"]))
        self.assertFalse(hostname_matches("10.0.0.1", ["*.0.0.1"]))
        self.assertTrue(hostname_matches("cn.example.test", [], "cn.example.test"))
        self.assertFalse(hostname_matches("cn.example.test", ["other.test"], "cn.example.test"))


class TestFilesAndCli(unittest.TestCase):
    def test_load_certificates_errors(self):
        for data in (b"", b"-----BEGIN CERTIFICATE-----\n!!!\n-----END CERTIFICATE-----",
                     b"-----BEGIN PRIVATE KEY-----", b"x" * (5 << 20)):
            with self.assertRaises(ValueError):
                load_certificates(data)
        pem = fixture("rsa_chain.pem")
        with self.assertRaises(ValueError):
            load_certificates(pem * 6)  # 18 certificates

    def test_parse_target(self):
        self.assertEqual(parse_target("example.com"), ("example.com", 443))
        self.assertEqual(parse_target("example.com:8443"), ("example.com", 8443))
        self.assertEqual(parse_target("[::1]:8443"), ("::1", 8443))
        self.assertEqual(parse_target("[::1]"), ("::1", 443))
        self.assertEqual(parse_target("2001:db8::1"), ("2001:db8::1", 443))
        for bad in ("host:0", "host:65536", "host:abc", ":443", "[::1", "[::1]x", "host:١"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    parse_target(bad)

    def test_cli_file_json(self):
        path = os.path.join(FIXTURES, "rsa_chain.pem")
        code, out, _ = run_cli(["--file", path, "--hostname", "x.wild.example.test",
                                "--json", "--warn-days", "1"])
        report = json.loads(out)[0]
        self.assertEqual(report["common_name"], "leaf.example.test")
        self.assertTrue(report["hostname_match"])
        self.assertEqual(len(report["chain"]), 3)
        self.assertEqual(report["chain_issues"], [])
        self.assertEqual(report["status"], "OK")
        self.assertEqual(code, 0)

    def test_cli_problems_exit_one(self):
        code, out, _ = run_cli(["--file", os.path.join(FIXTURES, "pathlen_chain.pem")])
        self.assertEqual(code, 1)
        self.assertIn("path length limit", out)
        code, out, _ = run_cli(["--file", os.path.join(FIXTURES, "rsa_chain.pem"),
                                "--hostname", "nope.example.test", "--json"])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)[0]["status"], "INVALID")
        code, out, _ = run_cli(["bad:port", "--file", "/nonexistent/cert.pem"])
        self.assertEqual(code, 1)
        self.assertEqual(out.count("ERROR"), 2)

    def test_cafile_that_cannot_be_used(self):
        for path in ("/nonexistent/ca.pem", __file__):
            with self.assertRaises(SystemExit) as caught:
                run_cli(["--cafile", path, "localhost:1"])
            self.assertEqual(caught.exception.code, 2)

    def test_error_row_is_not_called_expired(self):
        _, out, _ = run_cli(["bad:port", "--json"])
        report = json.loads(out)[0]
        self.assertEqual((report["status"], report["is_expired"]), ("ERROR", None))

    def test_certificate_text_cannot_forge_rows(self):
        der = fixture("leaf.der").replace(b"leaf.example.test", b"x\n\x1b[2Jok OK 999d ", 1)
        self.assertEqual(len(der), len(fixture("leaf.der")))
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "a.der")
            with open(path, "wb") as fh:
                fh.write(der)
            _, out, _ = run_cli(["--file", path])
        self.assertIn("x\\n\\x1b[2Jok OK 999d", out)
        self.assertNotIn("\x1b", out)


class TestUncommonInput(unittest.TestCase):
    def test_malformed_san_is_an_error(self):
        good = fixture("leaf.der")
        entry = b"\x82\x11leaf.example.test"
        self.assertIn(entry, good)
        for bad in (b"\x82\x11le\xfff.example.test", b"\x87\x11leaf.example.test", b"\x82\x7fleaf.example.test"):
            with self.subTest(bad=bad[:5]):
                with self.assertRaises(ValueError):
                    parse_certificate(good.replace(entry, bad))

    def test_international_host_names(self):
        self.assertTrue(hostname_matches("bücher.example", ["xn--bcher-kva.example"]))
        self.assertTrue(hostname_matches("www.BÜCHER.example", ["*.xn--bcher-kva.example"]))
        self.assertFalse(hostname_matches("bucher.example", ["xn--bcher-kva.example"]))
        self.assertFalse(hostname_matches("ü" * 80 + ".example", ["*.example"]))

    def test_compressed_ec_keys(self):
        checked = 0
        for cert, issuer in zip(parsed("ec_chain.pem"), parsed("ec_chain.pem")[1:]):
            curve = CURVES[issuer.public_key["curve"]]
            point = issuer.public_key["point"]
            short = bytes([2 + point[-1] % 2]) + point[1:1 + curve.size]
            self.assertEqual(curve.decode_point(short), curve.decode_point(point))
            other = bytes([short[0] ^ 1]) + short[1:]
            hash_name = {"ecdsa-with-SHA256": "sha256", "ecdsa-with-SHA384": "sha384"}[cert.signature_algorithm_name]
            self.assertTrue(verify_ecdsa(curve, short, hash_name, cert.tbs_raw, cert.signature))
            self.assertFalse(verify_ecdsa(curve, other, hash_name, cert.tbs_raw, cert.signature))
            checked += 1
        self.assertGreater(checked, 0)
        no_root = next(x for x in range(2, 50) if pow(x ** 3 - 3 * x + CURVES["P-256"].b, (CURVES["P-256"].p - 1) // 2,
                                                       CURVES["P-256"].p) != 1)
        with self.assertRaises(ValueError):
            CURVES["P-256"].decode_point(b"\x02" + no_root.to_bytes(32, "big"))

    def test_trusted_certificate_block(self):
        der = fixture("leaf.der")
        body = base64.encodebytes(der + b"\x30\x03\x0c\x01x")
        pem = b"-----BEGIN TRUSTED CERTIFICATE-----\n" + body + b"-----END TRUSTED CERTIFICATE-----\n"
        self.assertEqual(load_certificates(pem), [der])


@unittest.skipUnless(OPENSSL, "openssl not installed")
class TestLiveHandshake(unittest.TestCase):
    """Runs a local TLS server with throwaway certificates made at test time."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = cls.tmp.name

        def run(*args):
            subprocess.run([OPENSSL, *args], cwd=d, check=True, capture_output=True)
        run("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", "ca.key", "-out", "ca.pem",
            "-subj", "/CN=Live Test CA", "-days", "2",
            "-addext", "basicConstraints=critical,CA:TRUE",
            "-addext", "keyUsage=critical,keyCertSign,cRLSign")
        for name, days in (("good", "40"), ("soon", "3")):
            run("req", "-new", "-newkey", "rsa:2048", "-nodes", "-keyout", f"{name}.key",
                "-out", f"{name}.csr", "-subj", "/CN=localhost")
            with open(os.path.join(d, f"{name}.ext"), "w") as fh:
                fh.write("basicConstraints=CA:FALSE\nsubjectAltName=DNS:localhost,IP:127.0.0.1\n"
                         "authorityKeyIdentifier=keyid\nsubjectKeyIdentifier=hash\n")
            run("x509", "-req", "-in", f"{name}.csr", "-CA", "ca.pem", "-CAkey", "ca.key",
                "-days", days, "-extfile", f"{name}.ext", "-out", f"{name}.pem")
        cls.ca = os.path.join(d, "ca.pem")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def serve(self, name):
        d = self.tmp.name
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        bundle = os.path.join(d, f"{name}-bundle.pem")
        with open(bundle, "w") as out:
            for part in (f"{name}.pem", "ca.pem"):
                with open(os.path.join(d, part)) as fh:
                    out.write(fh.read())
        ctx.load_cert_chain(bundle, os.path.join(d, f"{name}.key"))
        listener = socket.create_server(("127.0.0.1", 0))
        listener.settimeout(0.1)
        stop = threading.Event()

        def loop():
            while not stop.is_set():
                try:
                    conn, _ = listener.accept()
                except TimeoutError:
                    continue
                except OSError:
                    return
                conn.settimeout(5)
                try:
                    with ctx.wrap_socket(conn, server_side=True) as tls:
                        tls.recv(1)
                except (OSError, ssl.SSLError):
                    pass
        thread = threading.Thread(target=loop, daemon=True)
        thread.start()

        def close():
            stop.set()
            thread.join(5)
            listener.close()
        self.addCleanup(close)
        return listener.getsockname()[1]

    def test_trusted_with_cafile(self):
        port = self.serve("good")
        info = CertificateChecker(timeout=5, cafile=self.ca).check_host("127.0.0.1", port)
        self.assertIsNone(info.error, info.error)
        self.assertIsNone(info.verify_error)
        self.assertTrue(info.hostname_match)
        self.assertEqual(len(info.chain), 2)
        self.assertEqual(info.chain_issues, [])
        self.assertGreaterEqual(info.days_remaining, 39)
        self.assertEqual(info.chain_days_remaining, 1)  # the CA expires first
        self.assertEqual(info.status(30), "WARN")
        self.assertEqual(info.status(0), "OK")

    def test_chain_sent_by_the_server_is_read_without_cafile(self):
        info = CertificateChecker(timeout=5).check_host("localhost", self.serve("good"))
        self.assertEqual([link.subject for link in info.chain], ["CN=localhost", "CN=Live Test CA"])
        self.assertEqual(info.chain_days_remaining, 1)

    def test_untrusted_still_reports_expiry(self):
        port = self.serve("soon")
        info = CertificateChecker(timeout=5).check_host("localhost", port)
        self.assertIsNone(info.error, info.error)
        self.assertIsNotNone(info.verify_error)
        self.assertEqual(info.common_name, "localhost")
        self.assertIn(info.days_remaining, (2, 3))
        self.assertEqual(info.status(30), "INVALID")
        strict = CertificateChecker(timeout=5, inspect_unverified=False).check_host("localhost", port)
        self.assertIsNotNone(strict.error)


if __name__ == "__main__":
    unittest.main()
