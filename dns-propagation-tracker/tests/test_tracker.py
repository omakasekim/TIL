import contextlib
import io
import socket
import struct
import threading
import unittest
from pathlib import Path
from unittest import mock

from dns_tracker.cli import main as cli_main
from dns_tracker.tracker import DNSTracker, RFC1035Dissector

ROOT = Path(__file__).resolve().parent.parent


def name(text):
    return b"".join(bytes([len(p)]) + p.encode() for p in text.split(".") if p) + b"\x00"


def rr(rtype, data, owner=b"\xc0\x0c", ttl=60):
    return owner + struct.pack("!HHIH", rtype, 1, ttl, len(data)) + data


def reply(query, records=(), rcode=0, flags=0x8180):
    return query[:2] + struct.pack("!HHHHH", flags | rcode, 1, len(records), 0, 0) + query[12:] + b"".join(records)


class FakeResolver:
    """Answers UDP queries on a loopback port with the packets that respond(query, n) returns."""
    def __init__(self, respond):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.respond = respond
        self.seen = 0
        self.thread = threading.Thread(target=self.loop)

    def loop(self):
        while True:
            data, peer = self.sock.recvfrom(4096)
            if data == b"stop":
                return
            self.seen += 1
            for packet in self.respond(data, self.seen):
                self.sock.sendto(packet, peer)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(b"stop", ("127.0.0.1", self.port))
        self.thread.join()
        self.sock.close()


class TestDissector(unittest.TestCase):
    def test_pointer_loops_end(self):
        for packet, offset in ((bytes(12) + b"\xc0\x0c", 12), (bytes(12) + b"\x01a\xc0\x0c", 12),
                               (bytes(12) + b"\xc0\x0e\xc0\x0c", 14), (bytes(12) + b"\xc0\x0e\x00", 12)):
            result = []

            def run():
                try:
                    result.append(RFC1035Dissector.decode_name(packet, offset))
                except ValueError as exc:
                    result.append(exc)
            worker = threading.Thread(target=run, daemon=True)
            worker.start()
            worker.join(0.5)
            with self.subTest(packet=packet[12:]):
                self.assertTrue(result and isinstance(result[0], ValueError), result)

    def test_record_types(self):
        query = DNSTracker.build_a_query("example.com", 7)
        soa = name("ns.example.com") + b"\x05admin\xc0\x0c" + struct.pack("!5I", 1, 2, 3, 4, 5)
        records = [rr(2, b"\x02ns\xc0\x0c"), rr(5, b"\x01w\xc0\x0c"), rr(15, b"\x00\x0a\x02mx\xc0\x0c"),
                   rr(15, b"\x00\x00\x00"), rr(16, b"\x07v=spf1 \x04-all"), rr(6, soa),
                   rr(28, socket.inet_pton(socket.AF_INET6, "2001:db8::1")), rr(99, b"\x01\x02")]
        answers = RFC1035Dissector.parse_packet(reply(query, records)).answers
        self.assertEqual([(r.record_type, r.data) for r in answers],
                         [("NS", "ns.example.com"), ("CNAME", "w.example.com"), ("MX", "10 mx.example.com"),
                          ("MX", "0 ."), ("TXT", "v=spf1 -all"),
                          ("SOA", "ns.example.com admin.example.com 1 2 3 4 5"),
                          ("AAAA", "2001:db8::1"), ("TYPE_99", "0102")])

    def test_every_cut_raises_value_error(self):
        query = DNSTracker.build_a_query("example.com", 7)
        packet = reply(query, [rr(5, b"\x01w\xc0\x0c"), rr(1, b"\x01\x02\x03\x04")])
        for cut in range(len(packet)):
            with self.subTest(cut=cut), self.assertRaises(ValueError):
                RFC1035Dissector.parse_packet(packet[:cut])


class TestQueryBuilding(unittest.TestCase):
    def test_wire_format(self):
        want = b"\x00\x07\x01\x00\x00\x01" + bytes(6) + b"\x07example\x03com\x00\x00\x01\x00\x01"
        self.assertEqual(DNSTracker.build_a_query("example.com", 7), want)
        self.assertEqual(DNSTracker.build_a_query("example.com.", 7), want)
        self.assertIn(b"\x0exn--mnchen-3ya\x02de\x00", DNSTracker.build_a_query("münchen.de"))

    def test_ids_vary(self):
        self.assertGreater(len({DNSTracker.build_a_query("a.b")[:2] for _ in range(50)}), 1)

    def test_invalid_names(self):
        for bad in ("", ".", "a..b", "a" * 64 + ".com", ".".join(["a" * 60] * 5), "https://example.com", "a b"):
            with self.subTest(name=bad), self.assertRaises(ValueError):
                DNSTracker.build_a_query(bad)


class TestResolverQueries(unittest.TestCase):
    def ask(self, respond, **kw):
        with FakeResolver(respond) as server:
            tracker = DNSTracker(**{"timeout": 0.1, **kw})
            return tracker.query_resolver("example.com", "127.0.0.1", server.port)

    def test_answer(self):
        a = rr(1, b"\x5d\xb8\xd8\x22")
        self.assertEqual(self.ask(lambda q, n: [reply(q, [a])]), (True, "Answer Count: 1"))

    def test_failures(self):
        cases = {
            "NXDOMAIN": lambda q, n: [reply(q, rcode=3)],
            "SERVFAIL": lambda q, n: [q[:2] + b"\x81\x82" + bytes(8)],
            "no A record": lambda q, n: [reply(q, [rr(5, b"\x01w\xc0\x0c")])],
            "answer too long": lambda q, n: [reply(q, [rr(1, b"\x01\x02\x03\x04")], flags=0x8380)],
            "malformed answer": lambda q, n: [reply(q, [b"\xc0"])],
            "no answer after 2": lambda q, n: [],
        }
        for want, respond in cases.items():
            with self.subTest(want=want):
                ok, detail = self.ask(respond)
                self.assertFalse(ok)
                self.assertTrue(detail.startswith(want), detail)

    def test_lost_first_packet_is_retried(self):
        self.assertTrue(self.ask(lambda q, n: [] if n == 1 else [reply(q, [rr(1, b"\x01\x02\x03\x04")])])[0])

    def test_wrong_id_or_question_is_ignored(self):
        good = [rr(1, b"\x01\x02\x03\x04")]

        def respond(q, n):
            other = DNSTracker.build_a_query("evil.test", struct.unpack("!H", q[:2])[0])
            return [reply(bytes([q[0] ^ 1]) + q[1:], rcode=3), reply(other, rcode=3), q, reply(q, good)]
        self.assertEqual(self.ask(respond, timeout=1.0), (True, "Answer Count: 1"))


class TestCli(unittest.TestCase):
    def run_cli(self, answers, domain="example.com"):
        """Each resolver address is served by the packet function in answers."""
        def exchange(tracker, query, ip, port):
            self.assertEqual(port, 53)
            packet = answers[ip](query)
            if packet is None:
                raise TimeoutError("timed out")
            return RFC1035Dissector.parse_packet(packet)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(DNSTracker, "_exchange", exchange):
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cli_main([domain])
        return code, out.getvalue(), err.getvalue()

    def test_readme_output_and_discrepancy(self):
        def serve(last):
            return lambda q: reply(q, [rr(1, bytes([192, 0, 2, last]))])
        ips = list(DNSTracker.RESOLVERS.values())
        code, out, _ = self.run_cli({ip: serve(1) for ip in ips})
        self.assertEqual(code, 0)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn(out, readme)

        code, out, _ = self.run_cli({**{ip: serve(1) for ip in ips}, ips[1]: serve(2)})
        self.assertEqual(code, 1)
        self.assertTrue(out.endswith("DISCREPANCY: resolvers returned different A records\n"
                                     "  Cloudflare, Quad9, OpenDNS: 192.0.2.1\n  Google: 192.0.2.2\n"), out)

        code, out, _ = self.run_cli({**{ip: serve(1) for ip in ips}, ips[3]: lambda q: None})
        self.assertEqual(code, 1)
        self.assertIn("FAIL - timed out", out)

    def test_bad_name_exits_two(self):
        code, _, err = self.run_cli({}, "a..b")
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("error: "))

    def test_installed_command(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('[project.scripts]\ndns-track = "dns_tracker.cli:main"\n', text)


if __name__ == "__main__":
    unittest.main()
