import contextlib
import io
import json
import math
import os
import random
import struct
import tempfile
import unittest
import zlib

from bloom_filter import BloomFilter, BloomFormatError, CountingBloomFilter
from bloom_filter.cli import main as cli_main
from bloom_filter.filter import _HEADER, MAGIC


def run_cli(argv, stdin_text=None):
    out, err = io.StringIO(), io.StringIO()
    old_stdin = None
    if stdin_text is not None:
        import sys
        old_stdin, sys.stdin = sys.stdin, io.StringIO(stdin_text)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli_main(argv)
    finally:
        if old_stdin is not None:
            import sys
            sys.stdin = old_stdin
    return code, out.getvalue(), err.getvalue()


def forge(header_fields, payload):
    """Builds a file with a correct checksum around arbitrary header values."""
    body = _HEADER.pack(*header_fields) + payload
    return body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)


class TestParameters(unittest.TestCase):
    def test_public_alias(self):
        self.assertIs(BloomFilter, CountingBloomFilter)

    def test_optimal_k_is_rounded(self):
        bf = CountingBloomFilter(capacity=1000, false_positive_rate=0.01)
        self.assertEqual(bf.k, 7)  # -log2(0.01) = 6.64
        self.assertGreaterEqual(bf.m, 9585)

    def test_invalid_parameters(self):
        for cap, p in [(0, 0.01), (-5, 0.01), (1.5, 0.01), (True, 0.01), (10, 0.0),
                       (10, 1.0), (10, -0.1), (10, float("nan")), (10, "0.1"),
                       (10 ** 12, 1e-9)]:
            with self.subTest(cap=cap, p=p):
                with self.assertRaises(ValueError):
                    CountingBloomFilter(capacity=cap, false_positive_rate=p)

    def test_bytes_items_and_type_errors(self):
        bf = CountingBloomFilter(100, 0.01)
        bf.add(b"\x00\xff raw")
        self.assertIn(b"\x00\xff raw", bf)
        bf.add("café")
        self.assertIn("café".encode("utf-8"), bf)  # str is hashed as UTF-8
        with self.assertRaises(TypeError):
            bf.add(42)


class TestProperties(unittest.TestCase):
    def test_no_false_negatives(self):
        rng = random.Random(7)
        bf = CountingBloomFilter(capacity=2000, false_positive_rate=0.01)
        items = [f"item-{rng.getrandbits(64)}" for _ in range(2000)]
        for it in items:
            bf.add(it)
        self.assertTrue(all(bf.contains(it) for it in items))
        self.assertEqual(len(bf), 2000)

    def test_empirical_false_positive_rate_at_capacity(self):
        bf = CountingBloomFilter(capacity=5000, false_positive_rate=0.01)
        for i in range(5000):
            bf.add(f"member-{i}")
        probes = 20000
        fp = sum(bf.contains(f"outsider-{i}") for i in range(probes))
        self.assertLess(fp / probes, 0.02)

    def test_reported_rate_follows_the_counters(self):
        bf = CountingBloomFilter(1000, 0.01)
        for _ in range(5000):
            bf.add("same")
        self.assertLess(bf.theoretical_fp_rate(), 1e-9)
        for i in range(2000):
            bf.add(f"in{i}")
        hits = sum(bf.contains(f"out{i}") for i in range(10000))
        self.assertAlmostEqual(bf.theoretical_fp_rate(), hits / 10000, delta=0.02)

    def test_remove_restores_counters(self):
        bf = CountingBloomFilter(capacity=500, false_positive_rate=0.01)
        bf.add("keep")
        snapshot = bytes(bf.storage)
        bf.add("drop")
        self.assertTrue(bf.remove("drop"))
        self.assertEqual(bytes(bf.storage), snapshot)
        self.assertFalse(bf.remove("never-added-xyz"))

    def test_estimated_cardinality(self):
        bf = CountingBloomFilter(capacity=10000, false_positive_rate=0.01)
        for i in range(3000):
            bf.add(f"k{i}")
        bf.add("k1")  # duplicates do not raise the distinct estimate much
        est = bf.estimated_cardinality()
        self.assertLess(abs(est - 3000) / 3000, 0.05)
        empty = CountingBloomFilter(100, 0.1)
        self.assertEqual(empty.estimated_cardinality(), 0.0)

    def test_full_filter_estimate_is_infinite(self):
        bf = CountingBloomFilter(capacity=1, false_positive_rate=0.5)
        bf.storage[:] = b"\x11" * bf.byte_count
        self.assertTrue(math.isinf(bf.estimated_cardinality()))
        self.assertIsNone(bf.stats()["estimated_cardinality"])

    def test_merge_is_union_and_saturates(self):
        a = CountingBloomFilter(1000, 0.01)
        b = CountingBloomFilter(1000, 0.01)
        for i in range(100):
            a.add(f"a{i}")
            b.add(f"b{i}")
        for _ in range(10):
            a.add("hot")
            b.add("hot")
        m = a.merge(b)
        self.assertTrue(all(m.contains(f"a{i}") and m.contains(f"b{i}") for i in range(100)))
        self.assertEqual(m.count, a.count + b.count)
        self.assertEqual(m._get_counter(m._hash_indices("hot")[0]), 15)
        self.assertEqual(len(a), 110)  # inputs untouched

    def test_merge_incompatible(self):
        with self.assertRaises(ValueError):
            CountingBloomFilter(1000, 0.01).merge(CountingBloomFilter(5000, 0.01))
        with self.assertRaises(TypeError):
            CountingBloomFilter(1000, 0.01).merge("nope")


class TestSerialization(unittest.TestCase):
    def setUp(self):
        self.bf = CountingBloomFilter(capacity=50, false_positive_rate=0.05)
        for i in range(30):
            self.bf.add(f"x{i}")

    def test_round_trip(self):
        data = self.bf.to_bytes()
        loaded = CountingBloomFilter.from_bytes(data)
        self.assertEqual(loaded.to_bytes(), data)
        self.assertEqual((loaded.m, loaded.k, loaded.count, loaded.capacity),
                         (self.bf.m, self.bf.k, self.bf.count, self.bf.capacity))
        self.assertTrue(all(loaded.contains(f"x{i}") for i in range(30)))

    def test_save_and_load_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "f.cbf")
            self.bf.save(path)
            self.assertEqual(CountingBloomFilter.load(path).to_bytes(), self.bf.to_bytes())
            self.assertEqual(os.listdir(d), ["f.cbf"])  # no temp file left behind

    def test_every_single_byte_corruption_is_rejected(self):
        data = self.bf.to_bytes()
        for pos in range(len(data)):
            corrupt = bytearray(data)
            corrupt[pos] ^= 0x5A
            with self.subTest(pos=pos):
                with self.assertRaises(BloomFormatError):
                    CountingBloomFilter.from_bytes(bytes(corrupt))

    def test_truncation_and_extension(self):
        data = self.bf.to_bytes()
        for cut in (0, 1, 4, _HEADER.size, len(data) - 1):
            with self.assertRaises(BloomFormatError):
                CountingBloomFilter.from_bytes(data[:cut])
        with self.assertRaises(BloomFormatError):
            CountingBloomFilter.from_bytes(data + b"\x00")

    def test_forged_headers_with_valid_checksum(self):
        payload = b"\x00" * 32
        cases = {
            "magic": (b"XXXX", 1, 3, 0, 64, 10, 0.01, 0),
            "version": (MAGIC, 9, 3, 0, 64, 10, 0.01, 0),
            "reserved": (MAGIC, 1, 3, 7, 64, 10, 0.01, 0),
            "k zero": (MAGIC, 1, 0, 0, 64, 10, 0.01, 0),
            "m zero": (MAGIC, 1, 3, 0, 0, 10, 0.01, 0),
            "m huge": (MAGIC, 1, 3, 0, 1 << 40, 10, 0.01, 0),
            "capacity": (MAGIC, 1, 3, 0, 64, 0, 0.01, 0),
            "fp nan": (MAGIC, 1, 3, 0, 64, 10, float("nan"), 0),
            "fp one": (MAGIC, 1, 3, 0, 64, 10, 1.0, 0),
            "size": (MAGIC, 1, 3, 0, 66, 10, 0.01, 0),
        }
        for name, fields in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(BloomFormatError):
                    CountingBloomFilter.from_bytes(forge(fields, payload))
        # One counter leaves no step for the second hash.
        with self.assertRaises(BloomFormatError):
            CountingBloomFilter.from_bytes(forge((MAGIC, 1, 1, 0, 1, 10, 0.01, 0), b"\x01"))
        # Odd counter count: the unused high nibble of the last byte must be zero.
        with self.assertRaises(BloomFormatError):
            CountingBloomFilter.from_bytes(forge((MAGIC, 1, 3, 0, 63, 10, 0.01, 0),
                                                 b"\x00" * 31 + b"\x10"))
        ok = CountingBloomFilter.from_bytes(forge((MAGIC, 1, 3, 0, 63, 10, 0.01, 0),
                                                  b"\x00" * 31 + b"\x01"))
        self.assertEqual(ok._get_counter(62), 1)

    def test_random_garbage_never_crashes(self):
        rng = random.Random(99)
        for _ in range(300):
            blob = bytes(rng.getrandbits(8) for _ in range(rng.randint(0, 120)))
            if rng.random() < 0.5:
                blob = MAGIC + blob
            with self.assertRaises(BloomFormatError):
                CountingBloomFilter.from_bytes(blob)


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "set.cbf")

    def tearDown(self):
        self.tmp.cleanup()

    def test_demo_still_works(self):
        code, out, _ = run_cli(["demo"])
        self.assertEqual(code, 0)
        self.assertIn("Contains 'test-item': True", out)

    def test_create_add_check_remove_stats(self):
        self.assertEqual(run_cli(["create", self.path, "--capacity", "500"])[0], 0)
        self.assertEqual(run_cli(["create", self.path])[0], 2)  # refuses overwrite
        self.assertEqual(run_cli(["add", self.path, "alice", "bob"])[0], 0)
        self.assertEqual(run_cli(["add", self.path, "--stdin"], "carol\n\ndave\r\n")[0], 0)
        code, out, _ = run_cli(["check", self.path, "alice", "dave", "--json"])
        self.assertEqual(code, 0)
        self.assertTrue(all(r["maybe_present"] for r in json.loads(out)["results"]))
        code, out, _ = run_cli(["check", self.path, "alice", "zzz-not-there"])
        self.assertEqual(code, 1)
        self.assertIn("absent\tzzz-not-there", out)
        self.assertEqual(run_cli(["remove", self.path, "bob"])[0], 0)
        self.assertEqual(run_cli(["check", self.path, "bob"])[0], 1)
        code, out, _ = run_cli(["stats", self.path, "--json"])
        stats = json.loads(out)
        self.assertEqual(stats["items_added"], 3)
        self.assertEqual(stats["capacity"], 500)

    def test_repeated_items_are_reported_one_by_one(self):
        run_cli(["create", self.path])
        run_cli(["add", self.path, "a"])
        self.assertEqual(run_cli(["remove", self.path, "a", "a"])[:2], (1, "removed\ta\nabsent\ta\n"))
        self.assertEqual(run_cli(["check", self.path, "a", "a"])[:2], (1, "absent\ta\nabsent\ta\n"))

    @unittest.skipUnless(os.name == "posix", "needs POSIX permissions and links")
    def test_saving_keeps_permissions_and_links(self):
        run_cli(["create", self.path])
        os.chmod(self.path, 0o640)
        link = os.path.join(self.tmp.name, "link.cbf")
        os.symlink("set.cbf", link)
        self.assertEqual(run_cli(["add", link, "zed"])[0], 0)
        self.assertTrue(os.path.islink(link))
        self.assertEqual(run_cli(["check", self.path, "zed"])[0], 0)
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o640)
        self.assertEqual(sorted(os.listdir(self.tmp.name)), ["link.cbf", "set.cbf"])

    def test_merge(self):
        other = os.path.join(self.tmp.name, "other.cbf")
        out_path = os.path.join(self.tmp.name, "merged.cbf")
        run_cli(["create", self.path])
        run_cli(["create", other])
        run_cli(["add", self.path, "a"])
        run_cli(["add", other, "b"])
        self.assertEqual(run_cli(["merge", out_path, self.path, other])[0], 0)
        self.assertEqual(run_cli(["check", out_path, "a", "b"])[0], 0)
        small = os.path.join(self.tmp.name, "small.cbf")
        run_cli(["create", small, "--capacity", "10"])
        code, _, err = run_cli(["merge", out_path, self.path, small, "--force"])
        self.assertEqual(code, 2)
        self.assertIn("incompatible", err)

    def test_errors_exit_two(self):
        code, _, err = run_cli(["stats", os.path.join(self.tmp.name, "missing.cbf")])
        self.assertEqual(code, 2)
        with open(self.path, "wb") as fh:
            fh.write(b"CBF1 not really")
        code, _, err = run_cli(["check", self.path, "x"])
        self.assertEqual(code, 2)
        self.assertIn("error:", err)
        code, _, err = run_cli(["add", self.path])
        self.assertEqual(code, 2)
        code, _, err = run_cli(["create", self.path + "2", "--fp-rate", "2"])
        self.assertEqual(code, 2)
        for options in (["--capacity", "1" + "0" * 400],
                        ["--capacity", str(1 << 65), "--fp-rate", "0.9999999999999999"]):
            code, _, err = run_cli(["create", self.path + "2", *options])
            self.assertEqual(code, 2)
            self.assertIn("error: capacity", err)


if __name__ == "__main__":
    unittest.main()
