import json
import math
import queue
import subprocess
import sys
import threading
from dataclasses import dataclass
from enum import Enum
from typing import List, Optional, Tuple

from .pumps import attack_parts, check_pattern

class ComplexityClass(Enum):
    SAFE_LINEAR = "O(N) Linear"
    POLYNOMIAL = "O(N^k) Polynomial Backtracking"
    EXPONENTIAL = "O(2^N) Catastrophic Exponential Backtracking"

@dataclass
class FuzzResult:
    pattern: str
    complexity: ComplexityClass
    growth_ratio: float  # time of the longest input divided by the one before it
    max_duration_sec: float
    timing_points: List[Tuple[int, float]]
    vulnerable: bool
    timed_out: bool = False  # a search was stopped; max_duration_sec is then a lower bound
    attack: Optional[Tuple[str, str, str]] = None  # prefix, repeated part, suffix

    @property
    def is_vulnerable(self) -> bool:
        return self.vulnerable

# Runs in a child process, because a search cannot be interrupted from Python.
# Reads one job per line and prints one [n, seconds] line for each input length.
_WORKER = """
import json, re, sys, time
compiled = None
for line in sys.stdin:
    job = json.loads(line)
    if compiled is None:
        compiled = re.compile(job["pattern"])
    for n in job["sizes"]:
        text = job["prefix"] + job["pump"] * n + job["suffix"]
        best, spent = None, 0.0
        for _ in range(5):
            start = time.perf_counter()
            compiled.search(text)
            took = time.perf_counter() - start
            best = took if best is None else min(best, took)
            spent += took
            if spent > job["repeat"]:
                break
        print(json.dumps([n, best]), flush=True)
        if best >= job["stop"]:
            break
    print("null", flush=True)
"""

class _Worker:
    """Child process that is killed when one answer takes too long."""

    def __init__(self, pattern: str, limit: float):
        self.pattern = pattern
        self.limit = limit
        self.process: Optional[subprocess.Popen] = None
        self.lines: "queue.Queue[str]" = queue.Queue()

    def _start(self) -> None:
        self.lines = queue.Queue()
        self.process = subprocess.Popen(
            [sys.executable, "-I", "-S", "-W", "ignore", "-c", _WORKER],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="ascii")
        threading.Thread(target=self._read, args=(self.process.stdout, self.lines), daemon=True).start()
        # An empty job: its answer shows that the interpreter is up.
        self._send({"pattern": self.pattern, "sizes": []})
        self.lines.get(timeout=30)

    @staticmethod
    def _read(stream, lines: "queue.Queue[str]") -> None:
        for line in stream:
            lines.put(line)
        lines.put("")

    def _send(self, job: dict) -> None:
        self.process.stdin.write(json.dumps(job) + "\n")
        self.process.stdin.flush()

    def close(self) -> None:
        if self.process is not None:
            self.process.kill()
            self.process.wait()
            self.process.stdin.close()
            self.process.stdout.close()
            self.process = None

    def measure(self, attack: Tuple[str, str, str], sizes: List[int],
                stop: float) -> Tuple[List[Tuple[int, float]], bool]:
        """Returns the (n, seconds) points and whether the last one was cut off."""
        if self.process is None:
            self._start()
        prefix, pump, suffix = attack
        self._send({"prefix": prefix, "pump": pump, "suffix": suffix, "sizes": sizes, "stop": stop,
                    "repeat": min(0.02, self.limit / 4)})
        points: List[Tuple[int, float]] = []
        while True:
            try:
                line = self.lines.get(timeout=self.limit)
            except queue.Empty:
                self.close()
                points.append((sizes[len(points)], self.limit))
                return points, True
            if not line:
                raise RuntimeError("regex worker stopped unexpectedly")
            point = json.loads(line)
            if point is None:
                return points, False
            points.append((point[0], point[1]))

class ReDoSFuzzer:
    """
    Regex algorithmic complexity fuzzer.
    Builds attack strings from the repeats of the pattern itself, times them at
    growing lengths, and tells linear, polynomial and exponential growth apart
    by the local exponent k = log(t2 / t1) / log(n2 / n1). Exponential growth
    b^n reaches measurable times at n * log(b) near 15, which is then its local
    exponent whatever the base, far above that of real polynomial cases.
    A pattern that passes is not proven safe: only these strings were tried.
    """
    SHORT_SIZES = (4, 5, 6, 8, 10, 12, 15, 19, 24, 30, 38, 48, 60)
    EXPONENTIAL_EXPONENT = 8.0
    POLYNOMIAL_EXPONENT = 1.5
    # Seconds; shorter searches are mostly noise and say nothing about growth.
    EXPONENTIAL_FLOOR = 2e-5
    POLYNOMIAL_FLOOR = 1e-4

    def __init__(self, timeout_threshold: float = 0.5):
        if not timeout_threshold > 0:
            raise ValueError("timeout_threshold must be positive")
        self.timeout_threshold = timeout_threshold

    @staticmethod
    def _exponent(points: List[Tuple[int, float]], min_span: float, floor: float) -> float:
        """Largest local exponent between an input and the next one at least min_span times longer."""
        best = 0.0
        for i, (n, t) in enumerate(points):
            # Times under the floor are raised to it, which can only lower the exponent.
            low = max(t, floor)
            longer = next(((m, u) for m, u in points[i + 1:] if m >= min_span * n), None)
            if longer is not None and longer[1] > low:
                best = max(best, math.log(longer[1] / low) / math.log(longer[0] / n))
        return best

    def _classify(self, points: List[Tuple[int, float]], timed_out: bool) -> ComplexityClass:
        if self._exponent(points, 1.01, self.EXPONENTIAL_FLOOR) >= self.EXPONENTIAL_EXPONENT:
            return ComplexityClass.EXPONENTIAL
        if timed_out and points[-1][0] <= 10:
            return ComplexityClass.EXPONENTIAL
        if timed_out or self._exponent(points, 1.9, self.POLYNOMIAL_FLOOR) >= self.POLYNOMIAL_EXPONENT:
            return ComplexityClass.POLYNOMIAL
        return ComplexityClass.SAFE_LINEAR

    def test_pattern(self, pattern_str: str, max_n: int = 1500) -> FuzzResult:
        """
        Tests a pattern with up to max_n repetitions of each attack string.
        Raises re.error when the pattern is not valid.
        """
        if max_n < 4:
            raise ValueError("max_n must be at least 4")
        check_pattern(pattern_str)
        pairs, suffixes = attack_parts(pattern_str)
        attacks = [(prefix, pump, suffix) for suffix in suffixes for prefix, pump in pairs]
        short = sorted({n for n in self.SHORT_SIZES if n <= max_n} | {min(max_n, self.SHORT_SIZES[-1])})
        long = sorted({n for n in (max_n, max_n // 2, max_n // 4, max_n // 8) if n > short[-1]})

        linear = ComplexityClass.SAFE_LINEAR
        result = FuzzResult(pattern_str, linear, 1.0, 0.0, [], False)
        worker = _Worker(pattern_str, self.timeout_threshold)
        try:
            # Exponential growth shows with short inputs, polynomial growth with long ones.
            for sizes, stop in ((short, self.timeout_threshold), (long, min(0.02, self.timeout_threshold))):
                for attack in attacks if sizes else ():
                    points, timed_out = worker.measure(attack, sizes, stop)
                    if not timed_out and self._classify(points, False) is not linear:
                        # Another program may have slowed one search: keep the faster of two rounds.
                        again, timed_out = worker.measure(attack, [n for n, _ in points], math.inf)
                        points = [(n, min(t, u)) for (n, t), (_, u) in zip(points, again)]
                    duration = max(t for _, t in points)
                    complexity = self._classify(points, timed_out)
                    if complexity is not linear or duration > result.max_duration_sec:
                        growth = points[-1][1] / points[-2][1] if len(points) > 1 else 1.0
                        result = FuzzResult(
                            pattern=pattern_str,
                            complexity=complexity,
                            growth_ratio=round(growth, 3),
                            max_duration_sec=duration,
                            timing_points=points,
                            vulnerable=complexity is not linear,
                            timed_out=timed_out,
                            attack=attack,
                        )
                    if complexity is not linear:
                        return result
        finally:
            worker.close()
        return result
