"""Veritasium Mathematical & Scientific Paradox Visualizations."""

from __future__ import annotations
import math
import numpy as np
from typing import List, Tuple

from math_video_engine.scenes.base import Scene
from math_video_engine.objects.base import VGroup
from math_video_engine.objects.coordinate_plane import NumberPlane
from math_video_engine.objects.geometry import Dot, Line, Rectangle, Circle, Arrow, Arc
from math_video_engine.objects.function_graph import FunctionGraph, ParametricCurve
from math_video_engine.objects.text import Text, MathLabel
from math_video_engine.animations.base import FadeIn, FadeOut, Wait
from math_video_engine.animations.transform import Create, Transform
from math_video_engine.animations.movement import Shift
from math_video_engine.colors import (
    BLUE, YELLOW, GREEN, RED, GOLD, WHITE, PURPLE, TEAL, GRAY_C, GRAY_D
)


def period_two_cycle(r: float) -> Tuple[float, float]:
    """The two values x_(n+1) = r * x_n * (1 - x_n) alternates between, for 3 <= r <= 1 + sqrt(6)."""
    spread = math.sqrt(max(0.0, (r - 3.0) * (r + 1.0)))
    return (r + 1.0 + spread) / (2.0 * r), (r + 1.0 - spread) / (2.0 * r)


def logistic_attractor(r: float, samples: int, settle: int = 2000) -> List[float]:
    """Values of the logistic map after settle steps, by iterating it from x = 0.5."""
    # At r = 4 the orbit of 0.5 is 1, 0, 0, ...; any other start shows the chaos
    x = 0.5 if r < 4.0 else 0.3
    for _ in range(settle):
        x = r * x * (1.0 - x)
    values = []
    for _ in range(samples):
        x = r * x * (1.0 - x)
        values.append(x)
    return values


def double_slit_intensity(sin_theta: float, slit_distance: float, slit_width: float, wavelength: float) -> float:
    """I / I_0 = cos^2(pi d sin(theta) / lambda) * sinc^2(pi a sin(theta) / lambda)."""
    envelope = float(np.sinc(slit_width * sin_theta / wavelength))  # np.sinc(x) = sin(pi x) / (pi x)
    return math.cos(math.pi * slit_distance * sin_theta / wavelength) ** 2 * envelope ** 2


class CollatzConjectureScene(Scene):
    """Visualizes Veritasium's 'The Simplest Math Problem No One Can Solve' (3x + 1 Collatz Conjecture)."""

    def construct(self) -> None:
        title = Text("The Collatz Conjecture (Veritasium: The 3x+1 Problem)", point=(0.0, 3.4), font_size=24, color=WHITE)
        rule = MathLabel("n -> n / 2 (if even)  |  n -> 3n + 1 (if odd)", point=(0.0, 2.8), color=GOLD)
        status = Text("Every tested number eventually collapses into the 4 -> 2 -> 1 loop", point=(0.0, 2.3), font_size=18, color=YELLOW)

        plane = NumberPlane(
            x_range=(-6.0, 6.0, 1.0),
            y_range=(-3.5, 3.5, 1.0)
        )
        self.add(plane, title, rule, status)

        # Hailstone trajectory for start number 27 (famous 111-step ascent peaking at 9232)
        # We visualize normalized steps for start = 7: [7, 22, 11, 34, 17, 52, 26, 13, 40, 20, 10, 5, 16, 8, 4, 2, 1]
        trajectory = [7, 22, 11, 34, 17, 52, 26, 13, 40, 20, 10, 5, 16, 8, 4, 2, 1]
        max_val = 52.0
        n_steps = len(trajectory)

        start_lbl = MathLabel(f"Seed n = {trajectory[0]} (Reaches peak {int(max_val)}, collapses to 1 in {n_steps - 1} steps)", point=(0.0, -2.8), color=GREEN, font_size=18)
        self.add(start_lbl)

        # Plot discrete trajectory points in world coordinates
        coords = []
        for i, val in enumerate(trajectory):
            wx = -5.0 + (i / (n_steps - 1)) * 10.0
            wy = -1.5 + (val / max_val) * 3.2
            coords.append((wx, wy))

        dots = []
        lines = []
        for i in range(len(coords)):
            d = Dot(point=coords[i], radius=0.08, color=YELLOW if i < len(coords) - 3 else RED)
            dots.append(d)
            if i > 0:
                line = Line(start=coords[i - 1], end=coords[i], color=BLUE if coords[i][1] < coords[i-1][1] else GOLD, stroke_width=2.5)
                lines.append(line)

        self.add(dots[0])
        self.wait(0.5)

        for i in range(len(lines)):
            self.play(Create(lines[i]), FadeIn(dots[i + 1]), run_time=0.15)

        loop_box = Rectangle(width=1.9, height=0.8, center=(4.375, -1.35), stroke_color=RED, fill_color="#241018", fill_opacity=0.8, z_index=-1)
        loop_lbl = Text("4 -> 2 -> 1 Loop", point=(4.375, -0.65), font_size=18, color=RED)
        self.play(Create(loop_box), FadeIn(loop_lbl), run_time=0.8)
        self.wait(1.0)


class LogisticMapChaosScene(Scene):
    """Visualizes Veritasium's 'This Equation Will Change How You See The World' (Logistic Map & Chaos)."""

    def construct(self) -> None:
        title = Text("The Logistic Map and Chaos (Veritasium)", point=(0.0, 3.4), font_size=24, color=WHITE)
        formula = MathLabel("x_(n+1) = r * x_n * (1 - x_n)   [Period Doubling -> Chaos]", point=(0.0, 2.8), color=GOLD)
        feigen = Text("Feigenbaum Constant delta ~ 4.6692016... (Universal scaling ratio)", point=(0.0, 2.3), font_size=17, color=YELLOW)

        plane = NumberPlane(
            x_range=(-6.0, 6.0, 1.0),
            y_range=(-3.5, 3.5, 1.0)
        )
        self.add(plane, title, formula, feigen)

        # Axes labels: r in [2.4, 4.0] -> world x in [-5.0, 5.0]
        # x_inf in [0, 1] -> world y in [-2.0, 1.5]
        def r_to_x(r: float) -> float:
            return -5.0 + ((r - 2.4) / (4.0 - 2.4)) * 10.0

        def pop_to_y(x: float) -> float:
            return -2.0 + x * 3.5

        r_axis_lbl = Text("Growth Parameter r (2.4 -> 4.0)", point=(0.0, -2.4), font_size=16, color=WHITE)
        self.add(r_axis_lbl)

        # r < 3: the population settles at the fixed point 1 - 1/r
        regime_1 = ParametricCurve(
            lambda r: (r_to_x(r), pop_to_y(1.0 - 1.0 / r)), t_range=(2.4, 3.0, 40), color=BLUE, stroke_width=3.0
        )
        r1_lbl = Text("Stable Fixed Point (r < 3)", point=(-3.3, 0.9), font_size=18, color=BLUE)

        # 3 < r < 1 + sqrt(6): it jumps between two values
        r_max = 1.0 + math.sqrt(6.0)
        branches = [
            ParametricCurve(
                lambda r, which=which: (r_to_x(r), pop_to_y(period_two_cycle(r)[which])),
                t_range=(3.0, r_max, 120), color=GREEN, stroke_width=3.0
            )
            for which in (0, 1)
        ]
        r2_lbl = Text("Period 2 Cycle", point=(0.0, 1.35), font_size=18, color=GREEN)

        self.play(Create(regime_1), FadeIn(r1_lbl), run_time=1.0)
        self.wait(0.5)
        self.play(*[Create(b) for b in branches], FadeIn(r2_lbl), run_time=1.2)
        self.wait(0.5)

        # Beyond that the cycle doubles again and again and, from r = 3.5699 on, never repeats.
        # Every column shows values of the map itself after it has settled.
        cascade = VGroup(*[
            Dot(point=(r_to_x(r), pop_to_y(x)), radius=0.012, color=TEAL)
            for r in np.linspace(r_max, 4.0, 110)
            for x in logistic_attractor(r, samples=36)
        ])
        chaos_x = r_to_x(3.5699)
        chaos_zone = Rectangle(width=5.0 - chaos_x, height=3.8, center=((5.0 + chaos_x) / 2.0, -0.2), stroke_color=RED, fill_color="#241018", fill_opacity=0.35, z_index=-1)
        chaos_lbl = Text("Deterministic Chaos (r > 3.5699)", point=(3.9, 1.95), font_size=18, color=RED)
        self.play(FadeIn(cascade), Create(chaos_zone), FadeIn(chaos_lbl), run_time=1.5)
        self.wait(1.5)


class HundredPrisonersRiddleScene(Scene):
    """Visualizes Veritasium's 'The Riddle That Seems Impossible Even If You Know The Answer'."""

    def construct(self) -> None:
        title = Text("The 100 Prisoners Problem (Veritasium)", point=(0.0, 3.4), font_size=24, color=WHITE)
        subtitle = MathLabel("Independent Random: (1/2)^100 ~ 8 * 10^-31  vs  Loop Strategy: 31.18%!", point=(0.0, 2.8), color=GOLD)
        strategy = Text("Strategy: Follow cycle permutations starting from your own prisoner number", point=(0.0, 2.3), font_size=17, color=YELLOW)

        self.add(title, subtitle, strategy)

        # Permutation cycle diagram
        cycle_nodes = [
            (0.0, 1.2, "Box 1 -> [7]"),
            (2.2, 0.4, "Box 7 -> [15]"),
            (1.8, -1.2, "Box 15 -> [42]"),
            (-1.8, -1.2, "Box 42 -> [88]"),
            (-2.2, 0.4, "Box 88 -> [1]"),
        ]

        dots = []
        labels = []
        for x, y, name in cycle_nodes:
            d = Dot(point=(x, y), radius=0.15, color=GREEN)
            lbl = Text(name, point=(x * 1.35, y * 1.25), font_size=15, color=WHITE)
            dots.append(d)
            labels.append(lbl)

        arrows = []
        for i in range(len(cycle_nodes)):
            p1 = cycle_nodes[i][:2]
            p2 = cycle_nodes[(i + 1) % len(cycle_nodes)][:2]
            arr = Arrow(start=p1, end=p2, color=YELLOW, stroke_width=3.0, tip_length=0.25)
            arrows.append(arr)

        self.wait(0.5)
        for i in range(len(dots)):
            self.play(FadeIn(dots[i]), FadeIn(labels[i]), Create(arrows[i]), run_time=0.4)

        result_box = Rectangle(width=10.0, height=1.1, center=(0.0, -2.6), stroke_color=GREEN, fill_color="#102418", fill_opacity=0.85)
        res_text = Text("All cycles at most 50 long. Probability = 1 - (1/51 + 1/52 + ... + 1/100) = 31.18%", point=(0.0, -2.6), font_size=18, color=GREEN)
        self.play(Create(result_box), FadeIn(res_text), run_time=0.8)
        self.wait(1.0)


class OptimalStoppingScene(Scene):
    """Visualizes Veritasium's 'The 37% Rule for Optimal Decision Making' (The Secretary Problem)."""

    def construct(self) -> None:
        title = Text("The 37% Rule: Optimal Stopping Problem (Veritasium)", point=(0.0, 3.4), font_size=24, color=WHITE)
        subtitle = MathLabel("Reject first n / e ~ 36.8% candidates, then select first exceeding benchmark", point=(0.0, 2.8), color=GOLD)
        prob = Text("Theoretical Maximum Success Probability: 1 / e ~ 36.79%", point=(0.0, 2.3), font_size=17, color=YELLOW)

        plane = NumberPlane()
        self.add(plane, title, subtitle, prob)

        # Graph success probability P(r) as a function of rejection threshold r in [0, 1]
        # P(r) = -r * ln(r)
        def p_success(r: float) -> float:
            if r <= 0.0 or r >= 1.0:
                return 0.0
            return -r * math.log(r)

        # Map r in [0, 1] -> world x in [-4.0, 4.0]
        # Map P(r) in [0, 0.45] -> world y in [-1.8, 1.8]
        def r_to_world(r: float) -> Tuple[float, float]:
            wx = -4.0 + r * 8.0
            wy = -1.8 + (p_success(r) / 0.45) * 3.2
            return wx, wy

        rs = np.linspace(0.01, 0.99, 120)
        pts = [r_to_world(r) for r in rs]
        curve_lines = [Line(start=pts[i], end=pts[i+1], color=BLUE, stroke_width=3.5) for i in range(len(pts)-1)]

        for l in curve_lines:
            self.add(l)

        # Optimum at r = 1/e ~ 0.368, P = 1/e ~ 0.368
        opt_r = 1.0 / math.e
        opt_wx, opt_wy = r_to_world(opt_r)

        opt_dot = Dot(point=(opt_wx, opt_wy), radius=0.12, color=GREEN)
        opt_line = Line(start=(opt_wx, -1.8), end=(opt_wx, opt_wy), color=GREEN, stroke_width=2.0)
        opt_lbl = MathLabel(f"Optimum: r = 1/e (36.8%), P = 36.8%", point=(opt_wx + 0.8, opt_wy + 0.3), color=GREEN, font_size=18)

        reject_zone = Rectangle(width=(opt_wx - (-4.0)), height=3.6, center=((-4.0 + opt_wx)/2.0, -0.2), stroke_color=RED, fill_color="#241018", fill_opacity=0.3, z_index=-1)
        reject_lbl = Text("Explore (Reject Phase: 36.8%)", point=((-4.0 + opt_wx)/2.0, -1.2), font_size=15, color=RED)

        select_zone = Rectangle(width=(4.0 - opt_wx), height=3.6, center=((opt_wx + 4.0)/2.0, -0.2), stroke_color=GREEN, fill_color="#102418", fill_opacity=0.3, z_index=-1)
        select_lbl = Text("Exploit (Select Phase: 63.2%)", point=((opt_wx + 4.0)/2.0, -1.2), font_size=15, color=GREEN)

        self.play(FadeIn(reject_zone), FadeIn(reject_lbl), run_time=0.8)
        self.play(FadeIn(select_zone), FadeIn(select_lbl), run_time=0.8)
        self.play(Create(opt_line), FadeIn(opt_dot), FadeIn(opt_lbl), run_time=1.0)
        self.wait(1.0)


class DoubleSlitInterferenceScene(Scene):
    """Visualizes Veritasium's 'The Quantum Experiment That Broke Reality' (Wave Interference)."""

    def construct(self) -> None:
        title = Text("Wave-Particle Duality: Double Slit Interference (Veritasium)", point=(0.0, 3.4), font_size=24, color=WHITE)
        subtitle = MathLabel("Intensity I(theta) = I_0 * cos^2(pi*d*sin(theta)/lambda) * sinc^2(pi*a*sin(theta)/lambda)", point=(0.0, 2.8), color=GOLD)
        self.add(title, subtitle)

        # Left: Slit barrier
        barrier_top = Line(start=(-4.5, 2.2), end=(-4.5, 0.7), color=WHITE, stroke_width=5.0)
        barrier_mid = Line(start=(-4.5, 0.3), end=(-4.5, -0.3), color=WHITE, stroke_width=5.0)
        barrier_bot = Line(start=(-4.5, -0.7), end=(-4.5, -2.2), color=WHITE, stroke_width=5.0)
        slit1_lbl = Text("Slit 1", point=(-5.2, 0.5), font_size=14, color=YELLOW)
        slit2_lbl = Text("Slit 2", point=(-5.2, -0.5), font_size=14, color=YELLOW)

        # Right: Detection screen
        screen = Line(start=(4.0, 2.2), end=(4.0, -2.2), color=GRAY_C, stroke_width=4.0)
        screen_lbl = Text("Detector Screen", point=(4.8, 0.0), font_size=15, color=WHITE)

        self.add(barrier_top, barrier_mid, barrier_bot, slit1_lbl, slit2_lbl, screen, screen_lbl)

        # Brightness on the screen from the formula above. The slits are 0.4 wide and 1.0 apart,
        # the wavelength is 0.1 and the screen stands 8.5 away.
        fringes = VGroup()
        for y in np.linspace(-2.1, 2.1, 85):
            intensity = double_slit_intensity(y / math.hypot(y, 8.5), slit_distance=1.0, slit_width=0.4, wavelength=0.1)
            fringes.add(Line(start=(4.0, y), end=(4.0 - 1.8 * intensity, y), color=TEAL, stroke_width=3.0))

        self.wait(0.5)

        # Wavefronts spreading from each slit, every eighth one
        for r in [0.8, 1.6, 2.4, 3.2]:
            self.play(*[
                Create(Arc(radius=r, start_angle=-math.pi/4, angle=math.pi/2, center=(-4.5, y), color=BLUE, stroke_width=1.5))
                for y in (0.5, -0.5)
            ], run_time=0.3)

        self.play(Create(fringes), run_time=1.5)

        pattern_lbl = Text("Interference Fringe Pattern (Constructive / Destructive Waves)", point=(0.0, -3.1), font_size=18, color=TEAL)
        self.play(FadeIn(pattern_lbl), run_time=0.8)
        self.wait(1.0)
