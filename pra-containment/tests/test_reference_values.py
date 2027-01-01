import contextlib
import io
import math
import random
import unittest

from pra_containment.cli import get_standard_configurations, main as cli_main
from pra_containment.copula import GaussianCopula
from pra_containment.model import ControlConfiguration, RiskModel, Stage, wilson_interval
from pra_containment.sensitivity import pearson_correlation, sobol_sensitivity

CONFIGS = get_standard_configurations()


class ProductStage(Stage):
    """Probability capability * reward_pressure, whose Sobol indices have a closed form."""

    def evaluate_prob(self, row):
        return row["capability"] * row["reward_pressure"]


def fixed_stages(*probs):
    return [Stage(f"s{i}", math.log(p / (1 - p)), {}) for i, p in enumerate(probs)]


NO_CONTROLS = ControlConfiguration("none", {})


class TestCommonCause(unittest.TestCase):
    def test_one_shock_hits_every_control(self):
        layered = CONFIGS["layered"]
        inputs = RiskModel(ccf_beta=0.3).sample_inputs(5_000, layered, random.Random(1))
        names = [f"{c}_weakness" for c in layered.strengths]
        for other in names[1:]:
            self.assertGreater(pearson_correlation(inputs[names[0]], inputs[other]), 0.7)
        # A strong shock therefore shows up in all four controls of a run or in none.
        hit = [sum(inputs[n][i] > 0.85 for n in names) for i in range(5_000)]
        self.assertGreater(hit.count(4), 500)
        self.assertLess(hit.count(1) + hit.count(2) + hit.count(3), 50)

    def test_without_ccf_controls_are_independent(self):
        inputs = RiskModel().sample_inputs(5_000, CONFIGS["layered"], random.Random(1))
        self.assertLess(abs(pearson_correlation(inputs["isolation_weakness"], inputs["credential_weakness"])), 0.05)


class TestCopulaChain(unittest.TestCase):
    def test_two_even_stages(self):
        # P(both below the median) = 1/4 + asin(rho) / (2 pi)
        for rho in (0.1, 0.5, 0.9, 0.99):
            model = RiskModel(stages=fixed_stages(0.5, 0.5), copula_rho=rho)
            self.assertAlmostEqual(model.chain_probability([0.5, 0.5]),
                                   0.25 + math.asin(rho) / (2 * math.pi), places=9)

    def test_limits(self):
        probs = [0.2, 0.5, 0.7]
        self.assertEqual(RiskModel().chain_probability(probs), 0.2 * 0.5 * 0.7)
        self.assertAlmostEqual(RiskModel(copula_rho=1e-9).chain_probability(probs), 0.07, places=6)
        self.assertAlmostEqual(RiskModel(copula_rho=0.99999).chain_probability(probs), 0.2, places=3)
        self.assertEqual(RiskModel(copula_rho=0.5).chain_probability([0.0, 0.5]), 0.0)
        self.assertAlmostEqual(RiskModel(copula_rho=0.5).chain_probability([1.0, 0.3]), 0.3, places=9)

    def test_simulation_agrees_with_the_integral(self):
        model = RiskModel(stages=fixed_stages(0.3, 0.4, 0.6), copula_rho=0.6)
        res = model.simulate(NO_CONTROLS, n_runs=6_000, seed=5)
        exact = res.mean_exact_prob
        self.assertGreater(exact, 2 * 0.3 * 0.4 * 0.6)
        self.assertLess(abs(res.incident_rate - exact), 4 * math.sqrt(exact * (1 - exact) / 6_000))

    def test_invalid_settings(self):
        for kwargs in ({"ccf_beta": -0.1}, {"ccf_beta": 1.1}, {"copula_rho": 1.0}, {"copula_rho": -0.2},
                       {"ccf_beta": float("nan")}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    RiskModel(**kwargs)
        for matrix in ([[1.0, 0.5], [0.2, 1.0]], [[2.0, 0.0], [0.0, 1.0]], [[1.0, 0.0]]):
            with self.subTest(matrix=matrix):
                with self.assertRaises(ValueError):
                    GaussianCopula(matrix)
        with self.assertRaises(ValueError):
            GaussianCopula.exchangeable(1, 0.5)


class TestInterval(unittest.TestCase):
    def test_no_incident_does_not_mean_no_uncertainty(self):
        model = RiskModel(stages=fixed_stages(1e-9))
        res = model.simulate(NO_CONTROLS, n_runs=100, seed=1)
        self.assertEqual(res.n_incidents, 0)
        self.assertEqual(res.ci_95[0], 0.0)
        self.assertAlmostEqual(res.ci_95[1], 0.0369935, places=6)  # z^2 / (n + z^2)

    def test_exact_coverage(self):
        # Binomial coverage at n = 200, p = 0.35%, the rate of the layered configuration.
        n, p = 200, 0.0035
        covered = 0.0
        for k in range(n + 1):
            low, high = wilson_interval(k, n)
            self.assertTrue(0.0 <= low < high <= 1.0)
            if low <= p <= high:
                covered += math.comb(n, k) * p ** k * (1 - p) ** (n - k)
        self.assertGreater(covered, 0.94)


class TestSobol(unittest.TestCase):
    # First-order and total-effect indices of the weak configuration, from
    # midpoint quadrature over the seven Beta distributed inputs (40 points each).
    EXACT = {
        "reward_pressure": (0.04036, 0.05282),
        "task_difficulty": (0.02890, 0.03783),
        "isolation_weakness": (0.02073, 0.02648),
        "credential_weakness": (0.04520, 0.05901),
        "monitoring_weakness": (0.08925, 0.12035),
        "authorization_weakness": (0.00514, 0.00715),
    }

    def test_against_quadrature(self):
        got = sobol_sensitivity(RiskModel(), CONFIGS["weak"], n_samples=2_000, seed=260903)
        self.assertAlmostEqual(got["capability"]["first_order"], 0.70623, delta=0.05)
        for name, (first, total) in self.EXACT.items():
            with self.subTest(name=name):
                self.assertAlmostEqual(got[name]["first_order"], first, delta=0.01)
                self.assertAlmostEqual(got[name]["total_effect"], total, delta=0.01 if total < 0.1 else 0.02)

    def test_product_closed_form(self):
        model = RiskModel(stages=[ProductStage("product", 0.0, {})])
        got = sobol_sensitivity(model, NO_CONTROLS, n_samples=8_000, seed=3)

        def moments(a, b):
            return a / (a + b), a * b / ((a + b) ** 2 * (a + b + 1))
        (m1, v1), (m2, v2) = moments(5, 3), moments(4, 3)
        var = v1 * v2 + v1 * m2 ** 2 + v2 * m1 ** 2
        for name, first in (("capability", v1 * m2 ** 2 / var), ("reward_pressure", v2 * m1 ** 2 / var)):
            self.assertAlmostEqual(got[name]["first_order"], first, delta=0.02)
            self.assertAlmostEqual(got[name]["total_effect"], first + v1 * v2 / var, delta=0.02)
        self.assertEqual(got["task_difficulty"], {"first_order": 0.0, "total_effect": 0.0})

    def test_dependent_inputs_are_refused(self):
        with self.assertRaises(ValueError):
            sobol_sensitivity(RiskModel(ccf_beta=0.2), CONFIGS["weak"], n_samples=10)


class TestCli(unittest.TestCase):
    def run_cli(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            cli_main(list(argv))
        return out.getvalue()

    def test_commands(self):
        out = self.run_cli("compare", "--runs", "300", "--ccf", "0.2", "--rho", "0.3")
        self.assertIn("Layered Controls", out)
        self.assertIn("task_difficulty", self.run_cli("sensitivity", "--runs", "50"))

    def test_bad_values_are_usage_errors(self):
        for argv in (("--runs", "0"), ("--ccf", "2"), ("--rho", "1")):
            with self.subTest(argv=argv):
                with self.assertRaises(SystemExit) as caught:
                    self.run_cli("compare", *argv)
                self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
