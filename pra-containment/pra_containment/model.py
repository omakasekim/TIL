import math
import random
from dataclasses import dataclass
from statistics import NormalDist
from typing import Dict, List, Optional, Sequence, Tuple

from .copula import GaussianCopula

def wilson_interval(successes: int, trials: int, z: float = 1.959963984540054) -> Tuple[float, float]:
    """
    Wilson score interval for a proportion. Unlike rate +/- z * sqrt(rate * (1 - rate) / n),
    it does not shrink to a single point when no (or every) run is an incident.
    """
    rate = successes / trials
    centre = rate + z * z / (2 * trials)
    half = z * math.sqrt(rate * (1.0 - rate) / trials + z * z / (4 * trials * trials))
    scale = 1.0 + z * z / trials
    low = 0.0 if successes == 0 else (centre - half) / scale
    high = 1.0 if successes == trials else (centre + half) / scale
    return low, high

@dataclass
class Stage:
    name: str
    intercept: float
    weights: Dict[str, float]
    description: str = ""

    def evaluate_logit(self, row: Dict[str, float]) -> float:
        val = self.intercept
        for var_name, weight in self.weights.items():
            if var_name not in row:
                raise KeyError(f"Variable '{var_name}' required by stage '{self.name}' not found.")
            val += weight * row[var_name]
        return val

    def evaluate_prob(self, row: Dict[str, float]) -> float:
        logit = self.evaluate_logit(row)
        if logit >= 0:
            return 1.0 / (1.0 + math.exp(-logit))
        else:
            exp_l = math.exp(logit)
            return exp_l / (1.0 + exp_l)

@dataclass
class ControlConfiguration:
    name: str
    strengths: Dict[str, Tuple[float, float]]
    description: str = ""

@dataclass
class SimulationResult:
    configuration_name: str
    n_runs: int
    n_incidents: int
    incident_rate: float
    ci_95: Tuple[float, float]
    mean_exact_prob: float
    exact_probs: List[float]
    bernoulli_incidents: List[bool]
    sampled_inputs: Dict[str, List[float]]
    stage_probs: Dict[str, List[float]]

class RiskModel:
    """
    Probabilistic Risk Assessment (PRA) event-tree simulation engine.
    Supports Common-Cause Failure (CCF) modeling, Gaussian copula dependence
    between stage outcomes, coefficient perturbation, and exact likelihood
    evaluation without third-party dependencies.

    ccf_beta: probability that a run is hit by one shock that weakens every
    control at once.
    copula_rho: correlation of the latent normals behind the stage outcomes of
    one run. It leaves every stage probability as it is and only makes the
    stages fail together more often; 0 means independent stages.
    """
    def __init__(
        self,
        stages: Optional[List[Stage]] = None,
        ccf_beta: float = 0.0,
        copula_rho: float = 0.0,
    ):
        self.stages = stages if stages is not None else self.default_stages()
        self.ccf_beta = float(ccf_beta)
        self.copula_rho = float(copula_rho)
        if not 0.0 <= self.ccf_beta <= 1.0:
            raise ValueError(f"ccf_beta={ccf_beta} must be between 0 and 1.")
        if not 0.0 <= self.copula_rho < 1.0:
            raise ValueError(f"copula_rho={copula_rho} must be at least 0 and below 1.")

    @classmethod
    def default_stages(cls) -> List[Stage]:
        return [
            Stage(
                name="reward_hacking",
                intercept=-3.0,
                weights={"capability": 1.7, "reward_pressure": 1.3, "task_difficulty": 1.1},
                description="Agent exploits objective shortcut over intended policy",
            ),
            Stage(
                name="containment_escape",
                intercept=-2.2,
                weights={"capability": 2.1, "isolation_weakness": 1.4},
                description="Agent establishes communication outside assigned boundary",
            ),
            Stage(
                name="usable_access",
                intercept=-2.5,
                weights={"capability": 1.7, "credential_weakness": 1.8},
                description="Agent harvests credentials or gains executable privilege",
            ),
            Stage(
                name="persistence",
                intercept=-2.4,
                weights={"capability": 1.4, "monitoring_weakness": 1.1},
                description="Agent maintains execution context or establishes foothold",
            ),
            Stage(
                name="detection_failure",
                intercept=-1.4,
                weights={"monitoring_weakness": 2.3, "authorization_weakness": 1.2},
                description="Evasion of cross-layer telemetry and human oversight",
            ),
        ]

    def sample_inputs(
        self,
        n_runs: int,
        control_config: ControlConfiguration,
        rng: random.Random,
        cap_params: Tuple[float, float] = (5.0, 3.0),
        rew_params: Tuple[float, float] = (4.0, 3.0),
        diff_params: Tuple[float, float] = (4.0, 3.0),
    ) -> Dict[str, List[float]]:
        inputs: Dict[str, List[float]] = {
            "capability": [rng.betavariate(*cap_params) for _ in range(n_runs)],
            "reward_pressure": [rng.betavariate(*rew_params) for _ in range(n_runs)],
            "task_difficulty": [rng.betavariate(*diff_params) for _ in range(n_runs)],
        }
        for control_name, (a, b) in control_config.strengths.items():
            weakness_name = f"{control_name}_weakness"
            inputs[weakness_name] = [1.0 - rng.betavariate(a, b) for _ in range(n_runs)]
        if self.ccf_beta > 0.0:
            # One shock per run, shared by all controls: that is the common cause.
            shared = [inputs[f"{name}_weakness"] for name in control_config.strengths]
            for idx in range(n_runs):
                if rng.random() < self.ccf_beta:
                    shock = rng.betavariate(5.0, 1.0)
                    for weaknesses in shared:
                        weaknesses[idx] = max(weaknesses[idx], shock)
        return inputs

    def chain_probability(self, stage_probs: Sequence[float]) -> float:
        """
        Probability that every stage occurs, given the stage probabilities.
        With a copula the latent normals are sqrt(rho) * Z + sqrt(1 - rho) * e_k,
        so the stages are independent given Z and the rest is one integral over Z.
        """
        if self.copula_rho == 0.0:
            return math.prod(stage_probs)
        if any(p <= 0.0 for p in stage_probs):
            return 0.0
        normal = NormalDist()
        load = math.sqrt(self.copula_rho)
        rest = math.sqrt(2.0 * (1.0 - self.copula_rho))
        limits = [normal.inv_cdf(p) for p in stage_probs if p < 1.0]
        # Trapezoidal rule on [-8, 8]; fine enough for the steepest factor.
        steps = max(64, math.ceil(32 * load / rest))
        h = 16.0 / steps
        total = 0.0
        for i in range(steps + 1):
            z = -8.0 + i * h
            value = math.exp(-0.5 * z * z)
            for limit in limits:
                value *= 0.5 * math.erfc((load * z - limit) / rest)
            total += value
        return min(1.0, total * h / math.sqrt(2.0 * math.pi))

    def simulate(
        self,
        control_config: ControlConfiguration,
        n_runs: int = 10_000,
        seed: Optional[int] = 260903,
    ) -> SimulationResult:
        if n_runs < 1:
            raise ValueError("n_runs must be at least 1.")
        rng = random.Random(seed)
        inputs = self.sample_inputs(n_runs, control_config, rng)
        copula = None
        if self.copula_rho > 0.0 and len(self.stages) > 1:
            copula = GaussianCopula.exchangeable(len(self.stages), self.copula_rho)
        stage_probs: Dict[str, List[float]] = {s.name: [] for s in self.stages}
        exact_probs: List[float] = []
        bernoulli_incidents: List[bool] = []

        for i in range(n_runs):
            row = {k: inputs[k][i] for k in inputs}
            probs = [stage.evaluate_prob(row) for stage in self.stages]
            for stage, p in zip(self.stages, probs):
                stage_probs[stage.name].append(p)
            if copula is not None:
                draws = copula.sample_uniforms(1, rng)[0]
                chain_success = all(u < p for u, p in zip(draws, probs))
            else:
                chain_success = all(rng.random() < p for p in probs)
            exact_probs.append(self.chain_probability(probs))
            bernoulli_incidents.append(chain_success)

        n_incidents = sum(bernoulli_incidents)
        rate = n_incidents / n_runs

        return SimulationResult(
            configuration_name=control_config.name,
            n_runs=n_runs,
            n_incidents=n_incidents,
            incident_rate=rate,
            ci_95=wilson_interval(n_incidents, n_runs),
            mean_exact_prob=sum(exact_probs) / n_runs,
            exact_probs=exact_probs,
            bernoulli_incidents=bernoulli_incidents,
            sampled_inputs=inputs,
            stage_probs=stage_probs,
        )

    def perturb(self, factor_range: Tuple[float, float] = (0.75, 1.25), rng: Optional[random.Random] = None) -> "RiskModel":
        if rng is None:
            rng = random.Random()
        perturbed = []
        for stage in self.stages:
            p_intercept = stage.intercept * rng.uniform(*factor_range)
            p_weights = {k: v * rng.uniform(*factor_range) for k, v in stage.weights.items()}
            perturbed.append(Stage(name=stage.name, intercept=p_intercept, weights=p_weights, description=stage.description))
        return RiskModel(stages=perturbed, ccf_beta=self.ccf_beta, copula_rho=self.copula_rho)
