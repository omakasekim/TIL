import contextlib
import io
import os
import socket
import statistics
import struct
import tempfile
import unittest

from pcap_flow.cli import main as cli_main
from pcap_flow.parser import FlowKey, FlowSummarizer, PcapReader, TCPState

A, B = "10.0.0.1", "10.0.0.2"
FIN, SYN, RST, PSH, ACK = 1, 2, 4, 8, 16
ETH4 = b"\x00" * 12 + b"\x08\x00"
MICRO, NANO = 0xA1B2C3D4, 0xA1B23C4D


def tcp(sport, dport, flags, seq=0, ack=0, data=b""):
    return struct.pack("!HHIIBBHHH", sport, dport, seq, ack, 5 << 4, flags, 65535, 0, 0) + data


def udp(sport, dport, data=b""):
    return struct.pack("!HHHH", sport, dport, 8 + len(data), 0) + data


def ipv4(src, dst, proto, body, options=b"", ident=1, frag=0):
    ihl = 5 + len(options) // 4
    return struct.pack("!BBHHHBBH", 0x40 | ihl, 0, ihl * 4 + len(body), ident, frag, 64, proto, 0) \
        + socket.inet_aton(src) + socket.inet_aton(dst) + options + body


def ipv6(src, dst, next_header, body):
    return struct.pack("!IHBB", 6 << 28, len(body), next_header, 64) \
        + socket.inet_pton(socket.AF_INET6, src) + socket.inet_pton(socket.AF_INET6, dst) + body


class CaptureTest(unittest.TestCase):
    def capture(self, frames, endian="<", magic=MICRO, link=1, times=None, wire=None, tail=b""):
        handle, path = tempfile.mkstemp(suffix=".pcap")
        self.addCleanup(os.remove, path)
        with os.fdopen(handle, "wb") as fh:
            fh.write(struct.pack(endian + "IHHiIII", magic, 2, 4, 0, 0, 65535, link))
            for i, frame in enumerate(frames):
                sec, frac = times[i] if times else (1_700_000_000, i)
                fh.write(struct.pack(endian + "IIII", sec, frac, len(frame), wire or len(frame)) + frame)
            fh.write(tail)
        return path

    def flows(self, frames, **kwargs):
        return FlowSummarizer.summarize(self.capture(frames, **kwargs))

    def only(self, frames, **kwargs):
        flows = self.flows(frames, **kwargs)
        self.assertEqual(len(flows), 1, flows)
        return next(iter(flows.items()))

    def state(self, *segments):
        """segments: (sender, flags, seq, ack, payload length)"""
        frames = []
        for sender, flags, seq, ack, size in segments:
            ends = (A, B, 1000, 80) if sender == "a" else (B, A, 80, 1000)
            frames.append(ETH4 + ipv4(ends[0], ends[1], 6, tcp(ends[2], ends[3], flags, seq, ack, b"x" * size)))
        return self.only(frames)[1].tcp_state

    def run_cli(self, path):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli_main([path])
        return code, out.getvalue(), err.getvalue()


class TestFileFormat(CaptureTest):
    def test_byte_orders_and_timestamp_units(self):
        frame = ETH4 + ipv4(A, B, 17, udp(5000, 53))
        for endian in "<>":
            for magic, unit in ((MICRO, 1e-6), (NANO, 1e-9)):
                with self.subTest(endian=endian, magic=hex(magic)):
                    times = [(1_700_000_000, 999_999), (1_700_000_001, 0)] if magic == MICRO else \
                        [(1_700_000_000, 999_999_999), (1_700_000_001, 0)]
                    _, st = self.only([frame, frame], endian=endian, magic=magic, times=times)
                    self.assertEqual(st.inter_arrival_times, [unit])

    def test_iat_moments(self):
        frame = ETH4 + ipv4(A, B, 17, udp(5000, 53))
        ticks = [0, 1, 3, 10, 11, 25]
        _, st = self.only([frame] * 6, times=[(1_700_000_000, t) for t in ticks])
        gaps = [1e-6, 2e-6, 7e-6, 1e-6, 14e-6]
        self.assertAlmostEqual(st.mean_iat() / statistics.fmean(gaps), 1, places=12)
        self.assertAlmostEqual(st.variance_iat() / statistics.variance(gaps), 1, places=12)

    def test_other_files_are_refused(self):
        for head in (b"", b"GIF89a" + b"\0" * 40, b"\x0a\x0d\x0d\x0a" + b"\0" * 40, struct.pack("<I", MICRO)):
            with tempfile.NamedTemporaryFile() as fh:
                fh.write(head)
                fh.flush()
                with self.assertRaises(ValueError):
                    FlowSummarizer.summarize(fh.name)
                code, out, err = self.run_cli(fh.name)
                self.assertEqual((code, out), (2, ""))
                self.assertTrue(err.startswith("error: "))
        with self.assertRaises(ValueError):
            self.flows([b"\0" * 40], link=105)
        self.assertEqual(self.run_cli("/nonexistent.pcap")[0], 2)

    def test_truncated_file(self):
        frame = ETH4 + ipv4(A, B, 17, udp(5000, 53))
        for tail in (b"\0" * 7, struct.pack("<IIII", 1, 0, 60, 60) + b"\0" * 10):
            path = self.capture([frame], tail=tail)
            self.assertTrue(FlowSummarizer.scan(path).is_truncated)
            code, out, err = self.run_cli(path)
            self.assertEqual(code, 1)
            self.assertIn("10.0.0.1:5000", out)
            self.assertIn("ends in the middle", err)

    def test_float_timestamps_of_parse_packets(self):
        path = self.capture([b"abc"], times=[(12, 500_000)])
        self.assertEqual(list(PcapReader(path).parse_packets()), [(12.5, b"abc")])


class TestDissection(CaptureTest):
    def test_link_layers(self):
        packet = ipv4(A, B, 17, udp(5000, 53))
        want = (A, B, 5000, 53, "UDP")
        frames = {
            "ethernet": (1, ETH4 + packet),
            "vlan": (1, b"\0" * 12 + b"\x81\x00\x00\x05\x08\x00" + packet),
            "stacked vlan": (1, b"\0" * 12 + b"\x88\xa8\x00\x05\x81\x00\x00\x06\x08\x00" + packet),
            "raw": (101, packet),
            "loopback": (0, b"\x02\0\0\0" + packet),
            "linux any": (113, b"\0" * 14 + b"\x08\x00" + packet),
            "linux any v2": (276, b"\x08\x00" + b"\0" * 18 + packet),
        }
        for name, (link, frame) in frames.items():
            with self.subTest(link=name):
                self.assertEqual(self.only([frame], link=link)[0], want)

    def test_ip_options_do_not_shift_the_ports(self):
        frame = ETH4 + ipv4(A, B, 6, tcp(1000, 80, SYN), options=b"\x01" * 8)
        self.assertEqual(FlowSummarizer.dissect_ipv4_packet(frame), (FlowKey(A, B, 1000, 80, "TCP"), SYN))

    def test_ipv6_with_extension_headers(self):
        eth6 = b"\0" * 12 + b"\x86\xdd"
        plain = eth6 + ipv6("2001:db8::1", "2001:db8::2", 6, tcp(1000, 80, SYN))
        hop = eth6 + ipv6("2001:db8::1", "2001:db8::2", 0, b"\x06\x00" + b"\0" * 6 + tcp(1000, 80, SYN))
        key, st = self.only([plain, hop])
        self.assertEqual(key, ("2001:db8::1", "2001:db8::2", 1000, 80, "TCP"))
        self.assertEqual(st.packet_count, 2)
        code, out, _ = self.run_cli(self.capture([plain]))
        self.assertEqual(code, 0)
        self.assertIn("[2001:db8::1]:1000", out)

    def test_fragments_stay_in_their_flow(self):
        body = udp(5000, 53, bytes(range(200)) * 2)
        first = ETH4 + ipv4(A, B, 17, body[:200], ident=9, frag=0x2000)
        second = ETH4 + ipv4(A, B, 17, body[200:], ident=9, frag=200 // 8)
        key, st = self.only([first, second])
        self.assertEqual(key, (A, B, 5000, 53, "UDP"))
        self.assertEqual(st.packet_count, 2)
        six = b"\0" * 12 + b"\x86\xdd"
        f1 = six + ipv6("::1", "::2", 44, struct.pack("!BBHI", 17, 0, 1, 7) + body[:200])
        f2 = six + ipv6("::1", "::2", 44, struct.pack("!BBHI", 17, 0, 200, 7) + body[200:])
        self.assertEqual(self.only([f1, f2])[0], ("::1", "::2", 5000, 53, "UDP"))

    def test_bytes_count_the_packet_not_the_snapshot(self):
        frame = (ETH4 + ipv4(A, B, 6, tcp(1000, 80, ACK, data=b"x" * 1400)))
        _, st = self.only([frame[:60]], wire=len(frame))
        self.assertEqual(st.total_bytes, len(frame))

    def test_short_packets_do_not_crash(self):
        frame = ETH4 + ipv4(A, B, 6, tcp(1000, 80, SYN))
        six = b"\0" * 12 + b"\x86\xdd" + ipv6("::1", "::2", 0, b"\x06\x00" + b"\0" * 6 + tcp(1, 2, SYN))
        for whole in (frame, six):
            for size in range(len(whole) + 1):
                FlowSummarizer.dissect(whole[:size])
        scan = FlowSummarizer.scan(self.capture([frame, b"\0" * 12 + b"\x08\x06" + b"\0" * 28, frame[:20]]))
        self.assertEqual((scan.packet_count, scan.skipped_count, len(scan.flows)), (3, 2, 1))


class TestStateMachine(CaptureTest):
    OPEN = [("a", SYN, 100, 0, 0), ("b", SYN | ACK, 500, 101, 0), ("a", ACK, 101, 501, 0)]

    def test_handshake(self):
        self.assertEqual(self.state(*self.OPEN[:1]), TCPState.SYN_SENT)
        self.assertEqual(self.state(*self.OPEN[:2]), TCPState.SYN_RECEIVED)
        self.assertEqual(self.state(*self.OPEN), TCPState.ESTABLISHED)

    def test_refused_connection_is_closed(self):
        self.assertEqual(self.state(self.OPEN[0], ("b", RST | ACK, 0, 101, 0)), TCPState.CLOSED)

    def test_orderly_close(self):
        data = self.OPEN + [("a", ACK | PSH, 101, 501, 10), ("b", ACK, 501, 111, 0)]
        half = data + [("a", FIN | ACK, 111, 501, 0), ("b", ACK, 501, 112, 0)]
        self.assertEqual(self.state(*half), TCPState.FIN_WAIT)
        both = half + [("b", FIN | ACK, 501, 112, 0)]
        self.assertEqual(self.state(*both), TCPState.FIN_WAIT)
        self.assertEqual(self.state(*both, ("a", ACK, 112, 501, 0)), TCPState.FIN_WAIT)  # old ack
        self.assertEqual(self.state(*both, ("a", ACK, 112, 502, 0)), TCPState.CLOSED)

    def test_close_across_sequence_wraparound(self):
        top = 0xFFFFFFFF
        self.assertEqual(self.state(
            ("a", FIN | ACK, top - 4, 7, 5), ("b", FIN | ACK, 7, 1, 0), ("a", ACK, 1, 8, 0)), TCPState.CLOSED)

    def test_repeated_handshake_segments(self):
        self.assertEqual(self.state(*self.OPEN, self.OPEN[1]), TCPState.ESTABLISHED)
        self.assertEqual(self.state(*self.OPEN, self.OPEN[0]), TCPState.ESTABLISHED)

    def test_reuse_after_close_and_midstream_start(self):
        self.assertEqual(self.state(*self.OPEN, ("b", RST, 501, 0, 0), ("a", SYN, 9, 0, 0)), TCPState.SYN_SENT)
        self.assertEqual(self.state(("a", ACK | PSH, 5, 5, 3)), TCPState.ESTABLISHED)


if __name__ == "__main__":
    unittest.main()
