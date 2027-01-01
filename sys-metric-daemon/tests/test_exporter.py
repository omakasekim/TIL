import contextlib
import io
import random
import re
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from sys_metrics import cli
from sys_metrics.collector import MetricCollector
from sys_metrics.stream_stats import WelfordAccumulator

ROOT = Path(__file__).resolve().parent.parent


def run_cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def values(text):
    return {name: float(value) for name, value in re.findall(r"^(\w+) (\S+)$", text, re.MULTILINE)}


class TestStatistics(unittest.TestCase):
    def test_moments_against_direct_sums(self):
        rng = random.Random(3)
        data = [rng.expovariate(0.5) for _ in range(500)]
        acc = WelfordAccumulator()
        for x in data:
            acc.update(x)
        n = len(data)
        mean = sum(data) / n
        m2, m3, m4 = (sum((x - mean) ** k for x in data) / n for k in (2, 3, 4))
        self.assertAlmostEqual(acc.skewness(), m3 / m2 ** 1.5, places=9)
        self.assertAlmostEqual(acc.kurtosis(), m4 / m2 ** 2 - 3, places=9)

    def test_equal_values_have_no_shape(self):
        acc = WelfordAccumulator()
        self.assertEqual((acc.skewness(), acc.kurtosis()), (0.0, 0.0))
        acc.update(2.0)
        self.assertEqual((acc.skewness(), acc.kurtosis()), (0.0, 0.0))


class TestOnce(unittest.TestCase):
    def test_readme_lists_every_metric(self):
        code, out, _ = run_cli()
        self.assertEqual(code, 0)
        sample = re.search(r"Sample Output:\n\n```\n(.*?)```", (ROOT / "README.md").read_text(encoding="utf-8"),
                           re.DOTALL).group(1)
        self.assertEqual(list(values(out)), list(values(sample)))
        self.assertEqual(out.count("\n"), sample.count("\n"))

    def test_no_load_average(self):
        with mock.patch("os.getloadavg", side_effect=OSError("Load averages are unobtainable")):
            self.assertEqual(run_cli(), (2, "", "error: Load averages are unobtainable\n"))

    def test_installed_command(self):
        text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('[project.scripts]\nsys-metrics = "sys_metrics.cli:main"\n', text)


class TestServer(unittest.TestCase):
    def setUp(self):
        from sys_metrics.server import create_server
        self.server = create_server(MetricCollector())
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def test_statistics_build_up_over_requests(self):
        loads = [(x, 1.0, 1.0) for x in (1.0, 1.0, 8.0)]
        with mock.patch("os.getloadavg", side_effect=loads):
            for _ in loads:
                with self.opener.open(self.url + "/metrics", timeout=5) as response:
                    self.assertTrue(response.headers["Content-Type"].startswith("text/plain; version=0.0.4"))
                    got = values(response.read().decode())
        self.assertEqual(got["node_load1"], 8.0)
        self.assertAlmostEqual(got["node_load1_ewma"], 0.3 * 8 + 0.7 * 1, places=4)
        self.assertAlmostEqual(got["node_load1_variance"], 49 / 3, places=4)
        self.assertEqual(got["node_load_anomaly_flag"], 1.0)

    def test_other_paths(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.opener.open(self.url + "/", timeout=5)
        self.assertEqual(caught.exception.code, 404)
        caught.exception.close()

    def test_port_in_use_or_out_of_range(self):
        for port in (self.server.server_address[1], 70000):
            code, out, err = run_cli("--port", str(port))
            self.assertEqual((code, out), (2, ""))
            self.assertTrue(err.startswith("error: "))


if __name__ == "__main__":
    unittest.main()
