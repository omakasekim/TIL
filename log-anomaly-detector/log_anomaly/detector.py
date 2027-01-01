import math
import re
from collections import deque
from dataclasses import dataclass
from typing import Deque, Iterable, List, Optional, Tuple

@dataclass
class WindowScore:
    window_index: int
    event_count: int
    z_score: Optional[float]  # None until there are enough earlier windows
    is_anomaly: bool

@dataclass
class AnomalyPoint:
    index: int
    count: int
    ewma: float
    ucl: float
    lcl: float
    is_ewma_anomaly: bool
    is_cusum_anomaly: bool

class EWMAControlChart:
    """
    Statistical process control chart with adaptive Upper/Lower Control Limits.
    UCL_t = mu + L * sigma * sqrt( (alpha / (2 - alpha)) * (1 - (1 - alpha)^(2t)) )
    """
    def __init__(self, alpha: float = 0.2, l_sigma: float = 3.0):
        self.alpha = alpha
        self.l_sigma = l_sigma
        self.mean: Optional[float] = None
        self.variance: float = 1.0
        self.ewma: Optional[float] = None
        self.t: int = 0

    def fit_baseline(self, baseline: List[float]):
        if not baseline:
            return
        self.mean = sum(baseline) / len(baseline)
        var = sum((x - self.mean) ** 2 for x in baseline) / len(baseline)
        self.variance = var if var > 1e-6 else 1.0
        self.ewma = self.mean
        self.t = 0

    def step(self, x: float) -> Tuple[float, float, float, bool]:
        self.t += 1
        if self.mean is None:
            self.mean = x
            self.ewma = x
        self.ewma = self.alpha * x + (1.0 - self.alpha) * self.ewma
        sigma = math.sqrt(self.variance)
        factor = math.sqrt((self.alpha / (2.0 - self.alpha)) * (1.0 - (1.0 - self.alpha) ** (2 * self.t)))
        margin = self.l_sigma * sigma * factor
        ucl = self.mean + margin
        lcl = max(0.0, self.mean - margin)
        is_anomaly = self.ewma > ucl or self.ewma < lcl
        return self.ewma, ucl, lcl, is_anomaly

class PageHinkleyCUSUM:
    """Sequential CUSUM changepoint detector for abrupt log frequency surges."""
    def __init__(self, delta: float = 1.0, threshold: float = 20.0, alpha: float = 0.95):
        self.delta = delta
        self.threshold = threshold
        self.alpha = alpha
        self.mean = 0.0
        self.cumsum = 0.0
        self.min_cumsum = 0.0
        self.t = 0

    def step(self, x: float) -> bool:
        self.t += 1
        if self.t == 1:
            self.mean = x
        else:
            self.mean = self.alpha * self.mean + (1.0 - self.alpha) * x
        self.cumsum += (x - self.mean - self.delta)
        if self.cumsum < self.min_cumsum:
            self.min_cumsum = self.cumsum
        return (self.cumsum - self.min_cumsum) > self.threshold

class LogAnomalyDetector:
    """
    Detects log volume and distributional anomalies using EWMA control charts,
    Page-Hinkley CUSUM changepoint detection, rolling z-scores, and invariant
    template abstraction.
    """
    IP_REGEX = re.compile(r"\b(?:[0-9]{1,3}\.){3}[0-9]{1,3}\b")
    HEX_REGEX = re.compile(r"\b0x[0-9a-fA-F]+\b")
    NUM_REGEX = re.compile(r"\b[0-9]+\b")

    def __init__(self, ewma_alpha: float = 0.2, l_sigma: float = 3.0, cusum_threshold: float = 15.0,
                 z_threshold: float = 2.5, window: int = 30, min_history: int = 5):
        if not z_threshold > 0:
            raise ValueError("z_threshold must be positive")
        if not 2 <= min_history <= window:
            raise ValueError("min_history must be at least 2 and at most window")
        self.ewma_chart = EWMAControlChart(alpha=ewma_alpha, l_sigma=l_sigma)
        self.cusum_threshold = cusum_threshold
        self.z_threshold = z_threshold
        self.window = window
        self.min_history = min_history

    @classmethod
    def extract_template(cls, log_line: str) -> str:
        s = cls.IP_REGEX.sub("<IP>", log_line.strip())
        s = cls.HEX_REGEX.sub("<HEX>", s)
        s = cls.NUM_REGEX.sub("<NUM>", s)
        return s

    def evaluate_counts(self, counts: Iterable[int]) -> List[WindowScore]:
        """
        Scores each count against the mean and population standard deviation of
        the (up to `window`) counts before it. The count itself is left out of
        its own baseline: included, |z| could never exceed sqrt(n - 1), so a
        spike in a short series would be missed. Sigma is taken as at least one
        event, so a flat history does not divide by zero.
        """
        history: Deque[float] = deque(maxlen=self.window)
        scores: List[WindowScore] = []
        for idx, count in enumerate(counts):
            z: Optional[float] = None
            if len(history) >= self.min_history:
                mean = sum(history) / len(history)
                sigma = math.sqrt(sum((x - mean) ** 2 for x in history) / len(history))
                z = (count - mean) / max(sigma, 1.0)
            scores.append(WindowScore(idx, count, z, z is not None and abs(z) >= self.z_threshold))
            history.append(float(count))
        return scores

    def analyze_stream(self, series: List[int], baseline_window: int = 30) -> List[AnomalyPoint]:
        if len(series) < baseline_window:
            baseline = [float(x) for x in series]
        else:
            baseline = [float(x) for x in series[:baseline_window]]
        self.ewma_chart.fit_baseline(baseline)
        cusum = PageHinkleyCUSUM(threshold=self.cusum_threshold)

        points: List[AnomalyPoint] = []
        for idx, count in enumerate(series):
            ewma_val, ucl, lcl, is_ewma = self.ewma_chart.step(float(count))
            is_cusum = cusum.step(float(count))
            points.append(AnomalyPoint(
                index=idx,
                count=count,
                ewma=ewma_val,
                ucl=ucl,
                lcl=lcl,
                is_ewma_anomaly=is_ewma,
                is_cusum_anomaly=is_cusum,
            ))
        return points
