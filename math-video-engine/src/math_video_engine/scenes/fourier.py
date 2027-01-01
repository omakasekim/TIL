"""Fourier Transform and Harmonic Analysis Scenes."""

from __future__ import annotations
import math
import numpy as np
from math_video_engine.scenes.base import Scene
from math_video_engine.objects.coordinate_plane import NumberPlane
from math_video_engine.objects.geometry import Circle, Line, Dot
from math_video_engine.objects.base import MObject
from math_video_engine.objects.function_graph import FunctionGraph, ParametricCurve
from math_video_engine.objects.text import Text, MathLabel
from math_video_engine.animations.base import FadeIn, FadeOut, Wait
from math_video_engine.animations.transform import Create, Transform
from math_video_engine.colors import BLUE, YELLOW, GREEN, RED, WHITE, PURPLE, GOLD


class FourierEpicyclesScene(Scene):
    """Rotating complex vectors, tip to tail, trace z(t) = Sum c_k * exp(i * k * t) for t in [0, 2 pi]."""

    # (k, c_k, color): whole multiples of one frequency, so the curve closes after one turn
    TERMS = ((1, 1.8, YELLOW), (-2, 0.7, GREEN), (4, 0.3, RED))
    RUN_TIME = 8.0

    @classmethod
    def joints(cls, t: float) -> np.ndarray:
        """Where each vector starts, and the tip of the last one, at time t."""
        tips = np.cumsum([c * np.exp(1j * k * t) for k, c, _ in cls.TERMS])
        return np.array([(0.0, 0.0)] + [(z.real, z.imag) for z in tips])

    def construct(self) -> None:
        title = Text("Fourier Epicycles: Rotating Vectors Tracing Curves", point=(0.0, 3.4), font_size=24, color=WHITE)
        formula = MathLabel("z(t) = 1.8*exp(i*t) + 0.7*exp(-2i*t) + 0.3*exp(4i*t)", point=(0.0, 3.0), color=GOLD, font_size=22)

        plane = NumberPlane()
        self.add(plane, title, formula)

        joints = self.joints(0.0)
        circles = [Circle(radius=c, center=p, color="#304562", stroke_width=1.5) for (_, c, _), p in zip(self.TERMS, joints)]
        vectors = [
            Line(start=p, end=q, color=color, stroke_width=3.0)
            for (_, _, color), p, q in zip(self.TERMS, joints, joints[1:])
        ]
        tip_dot = Dot(point=joints[-1], radius=0.08, color=WHITE)
        trace = ParametricCurve(lambda t: self.joints(t)[-1], t_range=(0.0, 2.0 * math.pi, 600), color=BLUE, stroke_width=3.0)
        whole_curve = trace.points
        trace.points = whole_curve[:1]
        self.add(*circles, trace, *vectors, tip_dot)

        elapsed = 0.0

        def turn(_: MObject, dt: float) -> None:
            nonlocal elapsed
            elapsed = min(elapsed + dt, self.RUN_TIME)
            share = elapsed / self.RUN_TIME
            now = self.joints(2.0 * math.pi * share)
            for circle, vector, p, q in zip(circles, vectors, now, now[1:]):
                circle.center = p.copy()
                vector.start, vector.end = p.copy(), q.copy()
            tip_dot.point = now[-1].copy()
            trace.points = whole_curve[:max(1, int(round(share * len(whole_curve))))]

        trace.add_updater(turn)
        self.wait(self.RUN_TIME)
        self.wait(1.0)


class FourierWaveDecompositionScene(Scene):
    """Visualizes decomposing a square wave into its harmonic Fourier series."""

    def construct(self) -> None:
        title = Text("Harmonic Wave Decomposition", point=(0.0, 3.4), font_size=24, color=WHITE)
        formula = MathLabel("Square(t) ~ 4/pi * [sin(t) + 1/3*sin(3t) + 1/5*sin(5t)]", point=(0.0, 2.8), color=YELLOW)

        plane = NumberPlane()
        self.add(plane, title, formula)

        # Component 1: Fundamental sin(x)
        w1 = lambda x: (4.0 / np.pi) * np.sin(x)
        graph1 = FunctionGraph(w1, x_range=(-5.0, 5.0, 180), color=BLUE, stroke_width=3.0)
        label1 = MathLabel("1st Harmonic: sin(t)", point=(-2.8, 1.8), color=BLUE)

        # Component 1 + 2: sin(x) + (1/3)*sin(3x)
        w2 = lambda x: (4.0 / np.pi) * (np.sin(x) + (1.0 / 3.0) * np.sin(3.0 * x))
        graph2 = FunctionGraph(w2, x_range=(-5.0, 5.0, 220), color=GREEN, stroke_width=3.0)
        label2 = MathLabel("1st + 3rd Harmonics", point=(-2.8, 1.8), color=GREEN)

        # Component 1 + 2 + 3: sin(x) + (1/3)*sin(3x) + (1/5)*sin(5x)
        w3 = lambda x: (4.0 / np.pi) * (
            np.sin(x) + (1.0 / 3.0) * np.sin(3.0 * x) + (1.0 / 5.0) * np.sin(5.0 * x)
        )
        graph3 = FunctionGraph(w3, x_range=(-5.0, 5.0, 250), color=YELLOW, stroke_width=3.5)
        label3 = MathLabel("1st + 3rd + 5th Harmonics", point=(-2.8, 1.8), color=YELLOW)

        self.play(Create(graph1), FadeIn(label1), run_time=1.2)
        self.wait(0.8)

        self.play(
            Transform(graph1, graph2, run_time=1.5),
            Transform(label1, label2, run_time=1.5),
        )
        self.wait(0.8)

        self.play(
            Transform(graph1, graph3, run_time=1.5),
            Transform(label1, label3, run_time=1.5),
        )
        self.wait(1.0)
