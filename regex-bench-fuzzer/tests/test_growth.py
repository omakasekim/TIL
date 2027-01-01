import contextlib
import io
import math
import re
import time
import unittest

from regex_fuzzer.cli import main as cli_main
from regex_fuzzer.fuzzer import ComplexityClass, ReDoSFuzzer
from regex_fuzzer.pumps import attack_parts

LINEAR = ComplexityClass.SAFE_LINEAR
POLYNOMIAL = ComplexityClass.POLYNOMIAL
EXPONENTIAL = ComplexityClass.EXPONENTIAL


class TestPatterns(unittest.TestCase):
    def check(self, want, patterns):
        for pattern in patterns:
            with self.subTest(pattern=pattern):
                res = ReDoSFuzzer(timeout_threshold=0.1).test_pattern(pattern)
                self.assertEqual(res.complexity, want)
                self.assertEqual(res.is_vulnerable, want is not LINEAR)

    def test_exponential(self):
        # Only some of these react to runs of "a", "1", " " or "ab" followed by "!".
        self.check(EXPONENTIAL, (
            r"(a+)+$", r"^(x+x+)+y", r"^<(\w+\s*)*>$", r"^([^;]+)+$", r"^(foo|fo|o)+$", r"^(가+)+$"))

    def test_polynomial(self):
        self.check(POLYNOMIAL, (r"^\d*\d*x", r"a+$", r"^(.*),(.*),(.*);$", r"<!--.*-->"))

    def test_linear(self):
        self.check(LINEAR, (r"^[a-zA-Z0-9]+$", r"^(a|b)*$", r"^\d{4}-\d{2}$", r"^(?:[a-z]+\.)+[a-z]+$", r"(a*)*", ""))

    def test_reported_attack_is_slow_by_itself(self):
        pattern = r"^(x+x+)+y"
        res = ReDoSFuzzer(timeout_threshold=0.05).test_pattern(pattern)
        prefix, pump, suffix = res.attack
        compiled = re.compile(pattern)
        took = []
        for n in (6, 18):
            attack = prefix + pump * n + suffix
            self.assertIsNone(compiled.search(attack))
            # The fastest of several runs: a pause of the machine only ever adds time.
            runs = []
            for _ in range(5):
                start = time.process_time_ns()
                compiled.search(attack)
                runs.append(time.process_time_ns() - start)
            took.append(max(min(runs), 1))
        self.assertGreater(took[1], 20 * took[0])

    def test_search_is_stopped_at_the_limit(self):
        start = time.perf_counter()
        # This search would run for hours with 60 repeats.
        res = ReDoSFuzzer(timeout_threshold=0.05).test_pattern(r"^(a|a)*b")
        self.assertLess(time.perf_counter() - start, 5)
        self.assertTrue(res.is_vulnerable)


class TestClassification(unittest.TestCase):
    """Growth classes for computed times, so that no clock is involved."""

    def classify(self, time_of_n, sizes, limit=0.5):
        points = []
        for n in sizes:
            points.append((n, min(time_of_n(n), limit)))
            if points[-1][1] >= limit:
                return ReDoSFuzzer()._classify(points, True)
        return ReDoSFuzzer()._classify(points, False)

    def test_known_growth(self):
        short, long = ReDoSFuzzer.SHORT_SIZES, (187, 375, 750, 1500)
        for unit in (1e-9, 1e-8, 1e-7):
            for base in (1.5, 1.618, 2, 3, 10):
                with self.subTest(unit=unit, base=base):
                    self.assertEqual(self.classify(lambda n: unit * base ** n, short), EXPONENTIAL)
            with self.subTest(unit=unit):
                self.assertEqual(self.classify(lambda n: unit * n * n / 2, long), POLYNOMIAL)
                self.assertEqual(self.classify(lambda n: unit * n ** 3, short),
                                 POLYNOMIAL if unit * 60 ** 3 > 1e-3 else LINEAR)
                self.assertEqual(self.classify(lambda n: 1e-6 + unit * n, long), LINEAR)
                self.assertEqual(self.classify(lambda n: unit * n * math.log2(n), long), LINEAR)


class TestAttackParts(unittest.TestCase):
    def test_parts_come_from_the_pattern(self):
        pairs, suffixes = attack_parts(r"^user=([a-z]+;)*[^#]$")
        self.assertIn(("user=", "a;"), pairs)
        self.assertIn("#", suffixes)

    def test_nested_counts_stay_small(self):
        pairs, _ = attack_parts(r"^((((a{99}){99}){99}){99})+$")
        self.assertLessEqual(max(len(pump) for _, pump in pairs), 5000)


class TestCli(unittest.TestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli_main(list(argv))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_readme_command(self):
        code, out, _ = self.run_cli("(a+)+$", "--timeout", "0.1")
        self.assertEqual(code, 0)
        self.assertIn("Catastrophic Backtracking Detected: True", out)
        self.assertIn("Attack String: '' + 'a' * ", out)
        self.assertIn("Detected: False", self.run_cli("^abc$")[1])

    def test_errors(self):
        code, out, err = self.run_cli("(a")
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("error: invalid pattern"))
        self.assertEqual(self.run_cli("a", "--timeout", "0")[0], 2)


if __name__ == "__main__":
    unittest.main()
