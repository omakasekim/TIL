import contextlib
import io
import ipaddress
import random
import re
import unittest
from pathlib import Path

from ip_cidr_trie.trie import PatriciaTrie

ROOT = Path(__file__).resolve().parent.parent


class TestLookup(unittest.TestCase):
    def test_address_families_are_separate(self):
        trie = PatriciaTrie()
        trie.insert("10.0.0.0/8", "V4")
        self.assertIsNone(trie.find_longest_prefix("a00::1"))  # starts with the same 8 bits
        trie.insert("0.0.0.0/0", "DEFAULT4")
        self.assertIsNone(trie.find_longest_prefix("2001:db8::1"))
        trie.insert("::/0", "DEFAULT6")
        self.assertEqual(trie.find_longest_prefix("2001:db8::1"), "DEFAULT6")
        self.assertEqual(trie.find_longest_prefix("8.8.8.8"), "DEFAULT4")

    def test_invalid_rules_are_rejected(self):
        for cidr in ("10.0.0.0/33", "10.0.0.0/-1", "10.0.0.0/", "10.0.0.0/ 8", "10.0.0.0/8/8", "::/129",
                     "10.0.0/8", "10.0.0.256/32", "", "host/8", "10.0.0.0/\u0668"):
            with self.subTest(cidr=cidr), self.assertRaises(ValueError):
                PatriciaTrie().insert(cidr, "X")
        with self.assertRaises(ValueError):
            PatriciaTrie().find_longest_prefix("nowhere")

    def test_against_brute_force(self):
        rng = random.Random(20)
        for _ in range(40):
            # A small address pool makes nested and equal prefixes common.
            pool4 = [rng.getrandbits(32) for _ in range(4)]
            pool6 = [rng.getrandbits(128) for _ in range(4)] + [p << 96 for p in pool4]

            def near(pool, bits):
                return rng.choice(pool) ^ (rng.getrandbits(bits) >> rng.randint(0, bits))
            trie, rules = PatriciaTrie(), {}
            for i in range(40):
                six = rng.random() < 0.5
                addr = (ipaddress.IPv6Address if six else ipaddress.IPv4Address)(
                    near(pool6, 128) if six else near(pool4, 32))
                cidr = f"{addr}/{rng.randint(0, 128 if six else 32)}"
                trie.insert(cidr, i)
                rules[ipaddress.ip_network(cidr, strict=False)] = i
            for _ in range(60):
                six = rng.random() < 0.5
                addr = (ipaddress.IPv6Address if six else ipaddress.IPv4Address)(
                    near(pool6, 128) if six else near(pool4, 32))
                hits = [n for n in rules if n.version == addr.version and addr in n]
                want = rules[max(hits, key=lambda n: n.prefixlen)] if hits else None
                self.assertEqual(trie.find_longest_prefix(str(addr)), want, addr)

    def test_aggregation_of_mixed_families(self):
        self.assertEqual(
            PatriciaTrie.aggregate_routes(["2001:db8::/33", "10.0.0.0/25", "2001:db8:8000::/33", "10.0.0.128/25"]),
            ["10.0.0.0/24", "2001:db8::/32"])


class TestCli(unittest.TestCase):
    def run_cli(self, *argv):
        from ip_cidr_trie.cli import main as cli_main
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli_main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_readme_example(self):
        self.assertEqual(
            self.run_cli("--rule", "10.0.0.0/8=PRIVATE_NET", "--rule", "169.254.0.0/16=METADATA_BLOCKED",
                         "169.254.169.254"),
            (0, "169.254.169.254 -> METADATA_BLOCKED\n", ""))

    def test_values_may_contain_equals_signs(self):
        self.assertEqual(self.run_cli("--rule", "10.0.0.0/8=zone=a", "10.1.1.1")[1], "10.1.1.1 -> zone=a\n")

    def test_errors_exit_two(self):
        for argv in (["--rule", "10.0.0.0/33=X", "10.0.0.0"], ["--rule", "10.0.0.0/8", "nowhere"]):
            code, out, err = self.run_cli(*argv)
            self.assertEqual((code, out), (2, ""))
            self.assertTrue(err.startswith("error: "))

    def test_readme_python_example(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        code = re.search(r"```python\n(.*?)```", text, re.DOTALL).group(1)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            exec(compile(code, "README.md", "exec"), {})
        self.assertEqual(out.getvalue(), "HIGH_SECURITY_ZONE\n['192.168.0.0/23']\n")

    def test_installed_command(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('[project.scripts]\ncidr-trie = "ip_cidr_trie.cli:main"\n', text)


if __name__ == "__main__":
    unittest.main()
