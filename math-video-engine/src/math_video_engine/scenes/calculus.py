"""Calculus Video Scenes inspired by Essence of Calculus."""

from __future__ import annotations
import numpy as np
from typing import Callable
from math_video_engine.scenes.base import Scene
from math_video_engine.objects.coordinate_plane import NumberPlane
from math_video_engine.objects.function_graph import FunctionGraph, RiemannRectangles, TangentLine
from math_video_engine.objects.geometry import Dot, Line
from math_video_engine.objects.text import Text, MathLabel
from math_video_engine.animations.base import Animation, FadeIn, FadeOut
from math_video_engine.animations.transform import Create, Transform
from math_video_engine.colors import BLUE, YELLOW, GREEN, RED, WHITE, GOLD, PURPLE


def secant(f: Callable[[float], float], x0: float, dx: float, length: float, **style) -> Line:
    """Line through the points of f at x0 and x0 + dx, reaching length / 2 to either side of x0."""
    y0 = f(x0)
    direction = np.array([dx, f(x0 + dx) - y0])
    reach = 0.5 * length * direction / np.linalg.norm(direction)
    return Line(start=(x0, y0) - reach, end=(x0, y0) + reach, **style)


class SecantToTangent(Animation):
    """Let dx shrink towards 0 while the secant keeps passing through both points of the curve."""

    def __init__(self, line: Line, dot: Dot, f: Callable[[float], float], x0: float, dx: float, run_time: float):
        super().__init__(mobject=line, run_time=run_time)
        self.dot, self.f, self.x0, self.dx = dot, f, x0, dx

    def interpolate(self, alpha: float) -> None:
        # dx stops at 1/1000 of its first value: at 0 there is no second point to draw a line to
        dx = self.dx * (1.0 - 0.999 * alpha)
        now = secant(self.f, self.x0, dx, self.mobject.get_length())
        self.mobject.start, self.mobject.end = now.start, now.end
        self.dot.point = np.array([self.x0 + dx, self.f(self.x0 + dx)])


class DerivativeTangentScene(Scene):
    """Visualizes secant slope converging to instantaneous tangent: df/dx = lim(dx->0) dy/dx."""

    def construct(self) -> None:
        title = Text("Essence of Calculus: The Derivative Paradox", point=(0.0, 3.4), font_size=24, color=WHITE)
        formula = MathLabel("df/dx = lim(dx -> 0) [f(x + dx) - f(x)] / dx", point=(0.0, 2.8), color=YELLOW)

        plane = NumberPlane()
        self.add(plane, title, formula)

        # Function f(x) = 0.35 * x^2
        f = lambda x: 0.35 * x * x
        graph = FunctionGraph(f, x_range=(-4.0, 4.0, 150), color=BLUE, stroke_width=3.5)

        x0 = 1.5
        y0 = f(x0)
        target_dot = Dot(point=(x0, y0), radius=0.1, color=YELLOW)

        # Secant through (x0, f(x0)) and (x0 + dx, f(x0 + dx)), starting with dx = 1.5
        dx_init = 1.5
        moving_dot = Dot(point=(x0 + dx_init, f(x0 + dx_init)), radius=0.1, color=RED)
        secant_line = secant(f, x0, dx_init, length=6.5, color=RED, stroke_width=2.5)

        # Instantaneous tangent line
        tangent = TangentLine(f, x_0=x0, length=6.5, color=GREEN, stroke_width=3.5)

        self.play(Create(graph), run_time=1.2)
        self.play(FadeIn(target_dot), FadeIn(moving_dot), Create(secant_line), run_time=1.0)
        self.wait(0.5)

        # Converge dx -> 0: the second point slides down the curve and the secant turns with it
        self.play(SecantToTangent(secant_line, moving_dot, f, x0, dx_init, run_time=2.5))
        self.play(Transform(secant_line, tangent), FadeOut(moving_dot), run_time=0.6)
        tangent_label = MathLabel("Tangent Line (Slope = 1.05)", point=(4.9, 1.2), color=GREEN)
        self.play(FadeIn(tangent_label), run_time=0.8)
        self.wait(1.0)


class RiemannIntegralScene(Scene):
    """Visualizes integration as area under a curve approximated by Riemann sums."""

    def construct(self) -> None:
        title = Text("Integration: Riemann Sums Approximating Area", point=(0.0, 3.4), font_size=24, color=WHITE)
        integral_label = MathLabel("Area = Integral(0 to 3) [0.25*x^2 + 0.5] dx", point=(0.0, 2.8), color=GOLD)

        plane = NumberPlane()
        self.add(plane, title, integral_label)

        f = lambda x: 0.25 * x * x + 0.5
        graph = FunctionGraph(f, x_range=(-1.0, 4.0, 150), color=BLUE, stroke_width=3.5)
        self.add(graph)

        # Step 1: 4 coarse rectangles
        rects_4 = RiemannRectangles(f, x_range=(0.0, 3.0), num_rectangles=4, stroke_color=YELLOW, fill_color=YELLOW, fill_opacity=0.35)
        label_4 = Text("N = 4 Rectangles", point=(1.5, -0.6), color=YELLOW, font_size=18)

        # Step 2: 12 refined rectangles
        rects_12 = RiemannRectangles(f, x_range=(0.0, 3.0), num_rectangles=12, stroke_color=GREEN, fill_color=GREEN, fill_opacity=0.45)
        label_12 = Text("N = 12 Rectangles", point=(1.5, -0.6), color=GREEN, font_size=18)

        # Step 3: 30 fine rectangles
        rects_30 = RiemannRectangles(f, x_range=(0.0, 3.0), num_rectangles=30, stroke_color=BLUE, fill_color=BLUE, fill_opacity=0.55)
        label_30 = Text("N = 30 Rectangles -> Smooth Definite Integral", point=(1.5, -0.6), color=BLUE, font_size=18)

        self.play(Create(rects_4), FadeIn(label_4), run_time=1.5)
        self.wait(0.8)

        self.play(
            Transform(rects_4, rects_12, run_time=1.5),
            Transform(label_4, label_12, run_time=1.5),
        )
        self.wait(0.8)

        self.play(
            Transform(rects_4, rects_30, run_time=1.5),
            Transform(label_4, label_30, run_time=1.5),
        )
        self.wait(1.0)


class TaylorSeriesScene(Scene):
    """Visualizes Taylor polynomials approximating sin(x) to higher orders."""

    def construct(self) -> None:
        title = Text("Taylor Series: Polynomial Approximations of sin(x)", point=(0.0, 3.4), font_size=24, color=WHITE)

        plane = NumberPlane()
        self.add(plane, title)

        # Base curve sin(x)
        f_sin = lambda x: np.sin(x)
        graph_sin = FunctionGraph(f_sin, x_range=(-5.0, 5.0, 200), color=WHITE, stroke_width=3.5)
        sin_label = MathLabel("f(x) = sin(x)", point=(4.2, 1.2), color=WHITE)
        self.add(graph_sin, sin_label)

        # P_1(x) = x
        p1 = lambda x: x
        graph_p1 = FunctionGraph(p1, x_range=(-2.5, 2.5, 100), color=RED, stroke_width=3.0)
        label_p1 = MathLabel("P1(x) = x", point=(0.0, 2.7), color=RED)

        # P_3(x) = x - x^3/6
        p3 = lambda x: x - (x**3) / 6.0
        graph_p3 = FunctionGraph(p3, x_range=(-3.2, 3.2, 120), color=YELLOW, stroke_width=3.0)
        label_p3 = MathLabel("P3(x) = x - x^3/6", point=(0.0, 2.7), color=YELLOW)

        # P_5(x) = x - x^3/6 + x^5/120
        p5 = lambda x: x - (x**3) / 6.0 + (x**5) / 120.0
        graph_p5 = FunctionGraph(p5, x_range=(-4.0, 4.0, 150), color=GREEN, stroke_width=3.0)
        label_p5 = MathLabel("P5(x) = x - x^3/6 + x^5/120", point=(0.0, 2.7), color=GREEN)

        self.play(Create(graph_p1), FadeIn(label_p1), run_time=1.2)
        self.wait(0.8)

        self.play(
            Transform(graph_p1, graph_p3, run_time=1.5),
            Transform(label_p1, label_p3, run_time=1.5),
        )
        self.wait(0.8)

        self.play(
            Transform(graph_p1, graph_p5, run_time=1.5),
            Transform(label_p1, label_p5, run_time=1.5),
        )
        self.wait(1.0)
