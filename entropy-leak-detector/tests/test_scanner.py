import contextlib
import io
import os
import random
import string
import tempfile
import unittest
from pathlib import Path

from entropy_detector.cli import main as cli_main
from entropy_detector.detector import EntropyScanner

ROOT = Path(__file__).resolve().parent.parent
AWS_DOC_KEY = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"  # the sample key in Amazon's manuals


def random_tokens(alphabet, length, count=400, seed=11):
    rng = random.Random(seed)
    return ["".join(rng.choices(alphabet, k=length)) for _ in range(count)]


class TestDetection(unittest.TestCase):
    def setUp(self):
        self.scanner = EntropyScanner()

    def rate(self, tokens):
        return sum(bool(self.scanner.scan_text(t)) for t in tokens) / len(tokens)

    def test_hex_keys(self):
        for alphabet in ("0123456789abcdef", "0123456789ABCDEF"):
            for length in (20, 32, 40, 64):
                with self.subTest(length=length):
                    self.assertGreater(self.rate(random_tokens(alphabet, length)), 0.99)

    def test_single_case_and_mixed_keys(self):
        self.assertGreater(self.rate(random_tokens(string.ascii_lowercase + string.digits, 20)), 0.98)
        self.assertGreater(self.rate(random_tokens(string.ascii_uppercase + string.digits, 20)), 0.98)
        self.assertGreater(self.rate(random_tokens(string.ascii_letters + string.digits + "+/", 32)), 0.99)

    def test_identifiers_and_paths_are_not_secrets(self):
        names = ["calculate_normalized_compression_distance", "test_multiple_workers_share_connection",
                 "camelCaseIdentifierForTestingPurposes", "src/components/navigation/header_menu",
                 "AuthenticationConfigurationBuilder", "MAX_REQUEST_TIMEOUT_SECONDS_ALLOWED"]
        for name in names:
            with self.subTest(name=name):
                self.assertGreaterEqual(EntropyScanner.calculate_shannon_entropy(name), 3.8)
                self.assertEqual(self.scanner.scan_text(name), [])
        unfiltered = EntropyScanner(word_perplexity=0)
        self.assertEqual(len(unfiltered.scan_text(" ".join(names))), len(names))

    def test_numbers_and_repeats_are_not_secrets(self):
        self.assertEqual(self.scanner.scan_text("1234567890123456 00000000000000000000000000000a01 " + "=" * 40), [])

    def test_key_after_equals_sign(self):
        key = random_tokens("0123456789abcdef", 32, 1)[0]
        self.assertEqual([f.token for f in self.scanner.scan_text(f"API_KEY={key}")], [key])
        self.assertEqual([f.token for f in self.scanner.scan_text(f"k={AWS_DOC_KEY}==")], [AWS_DOC_KEY + "=="])

    def test_min_length_below_16_is_honoured(self):
        token = "q7Zx9Kd2Lw"
        self.assertEqual(len(EntropyScanner(threshold=3.0, min_length=10).scan_text(token)), 1)
        self.assertEqual(EntropyScanner(threshold=3.0, min_length=11).scan_text(token), [])

    def test_line_numbers_count_line_feeds_only(self):
        found = self.scanner.scan_text("a\x0cb\u2028c\r\n" + AWS_DOC_KEY + "\r\n")
        self.assertEqual([(f.line_number, f.context) for f in found], [(2, AWS_DOC_KEY)])


class TestBigramModel(unittest.TestCase):
    def test_rows_are_probabilities(self):
        weights = EntropyScanner().bigram_weights
        for a in "#" + string.ascii_lowercase:
            row = [2 ** w for pair, w in weights.items() if pair[0] == a]
            self.assertEqual(len(row), 27)
            self.assertAlmostEqual(sum(row), 1.0, places=9)

    def test_words_are_likelier_than_random_letters(self):
        scanner = EntropyScanner()
        words = scanner.calculate_markov_perplexity("marketingNewsletterHeading")  # not in the vocabulary
        letters = min(map(scanner.calculate_markov_perplexity, random_tokens(string.ascii_letters, 26, 50)))
        self.assertLess(words, 18)
        self.assertGreater(letters, 18)
        self.assertEqual(scanner.calculate_markov_perplexity(""), 1.0)


class TestCli(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli_main([str(a) for a in argv])
        return code, out.getvalue(), err.getvalue()

    def test_finding_matches_readme(self):
        path = self.dir / "config.yaml"
        path.write_text("\n" * 11 + f"secret: {AWS_DOC_KEY}\n", encoding="utf-8")
        code, out, _ = self.run_cli(path)
        self.assertEqual(code, 1)
        line = out.replace(str(self.dir) + os.sep, "")
        self.assertIn("\n" + line, (ROOT / "README.md").read_text(encoding="utf-8"))

    def test_clean_file(self):
        path = self.dir / "a.txt"
        path.write_text("nothing to see here\n", encoding="utf-8")
        self.assertEqual(self.run_cli(path), (0, "", ""))

    def test_folders_are_searched(self):
        for name in ("sub/deep/a.env", ".git/config", "sub/b.bin"):
            (self.dir / name).parent.mkdir(parents=True, exist_ok=True)
            (self.dir / name).write_bytes((b"\x00" if name.endswith("bin") else b"") + AWS_DOC_KEY.encode())
        (self.dir / "sub/c.txt").write_bytes(AWS_DOC_KEY.encode("utf-16"))
        code, out, _ = self.run_cli(self.dir)
        self.assertEqual(code, 1)
        self.assertEqual([line.split(":1: ")[0] for line in out.splitlines()],
                         [str(self.dir / "sub/c.txt"), str(self.dir / "sub/deep/a.env")])

    def test_missing_path_is_an_error(self):
        good = self.dir / "a.txt"
        good.write_text(AWS_DOC_KEY, encoding="utf-8")
        code, out, err = self.run_cli(self.dir / "missing.txt", good)
        self.assertEqual(code, 2)
        self.assertIn("missing.txt", err)
        self.assertIn(AWS_DOC_KEY, out)

    def test_installed_command(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('[project.scripts]\nentropy-detect = "entropy_detector.cli:main"\n', text)


if __name__ == "__main__":
    unittest.main()
