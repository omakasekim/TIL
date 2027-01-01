import contextlib
import io
import statistics
import unittest

from log_anomaly.cli import main as cli_main
from log_anomaly.detector import LogAnomalyDetector


class TestRollingZScore(unittest.TestCase):
    def test_spike_in_short_series(self):
        data = [100, 105, 98, 102, 101, 850, 99]
        flagged = [w.window_index for w in LogAnomalyDetector(z_threshold=2.5).evaluate_counts(data) if w.is_anomaly]
        self.assertEqual(flagged, [5])

    def test_against_statistics_module(self):
        data = [(i * 37) % 23 + 50 for i in range(60)]
        scores = LogAnomalyDetector(window=10).evaluate_counts(data)
        self.assertTrue(all(w.z_score is None and not w.is_anomaly for w in scores[:5]))
        for w in scores[5:]:
            base = data[max(0, w.window_index - 10):w.window_index]
            expected = (w.event_count - statistics.fmean(base)) / max(1.0, statistics.pstdev(base))
            self.assertAlmostEqual(w.z_score, expected, places=9)

    def test_drop_and_flat_history(self):
        scores = LogAnomalyDetector().evaluate_counts(iter([100] * 8 + [101, 20]))
        self.assertEqual([w.window_index for w in scores if w.is_anomaly], [9])
        self.assertEqual(scores[8].z_score, 1.0)

    def test_invalid_settings(self):
        for kwargs in ({"z_threshold": 0}, {"window": 3}, {"min_history": 1}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    LogAnomalyDetector(**kwargs)


class TestStreamState(unittest.TestCase):
    def test_repeated_analysis_gives_the_same_result(self):
        detector = LogAnomalyDetector()
        series = [100 + (i % 5) for i in range(50)] + [150] * 3
        self.assertEqual(detector.analyze_stream(series), detector.analyze_stream(series))


class TestCli(unittest.TestCase):
    def test_readme_command(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli_main("12 15 14 13 16 14 15 280 14 13".split())
        lines = out.getvalue().splitlines()
        self.assertEqual(code, 0)
        self.assertEqual(len(lines), 10)
        self.assertEqual([i for i, line in enumerate(lines) if "ANOMALY" in line], [7])


if __name__ == "__main__":
    unittest.main()
