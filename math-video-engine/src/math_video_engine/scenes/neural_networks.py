"""Neural Network and Deep Learning Scenes."""

from __future__ import annotations
import numpy as np
from typing import List, Tuple
from math_video_engine.scenes.base import Scene
from math_video_engine.objects.coordinate_plane import NumberPlane
from math_video_engine.objects.neural import NeuralNetworkMObject
from math_video_engine.objects.geometry import Dot, Line
from math_video_engine.objects.function_graph import ParametricCurve
from math_video_engine.objects.text import Text, MathLabel
from math_video_engine.animations.base import FadeIn, FadeOut, Wait
from math_video_engine.animations.transform import Create
from math_video_engine.animations.movement import Shift
from math_video_engine.colors import BLUE, YELLOW, GREEN, RED, WHITE, GOLD


class NeuralNetworkArchitectureScene(Scene):
    """Visualizes multi-layer feedforward network and signal activation flow."""

    def construct(self) -> None:
        title = Text("Neural Networks: Deep Feedforward Architecture", point=(0.0, 3.4), font_size=24, color=WHITE)
        subtitle = MathLabel("a^(L) = sigma(W * a^(L-1) + b)", point=(0.0, 2.8), color=GOLD)

        network = NeuralNetworkMObject(
            layer_sizes=[3, 4, 4, 2],
            layer_spacing=2.6,
            neuron_spacing=1.1,
            center=(0.0, -0.4)
        )
        self.add(title, subtitle, network)

        layer_labels = [
            Text("Input", point=(-3.9, -2.5), font_size=18, color=WHITE),
            Text("Hidden 1", point=(-1.3, -2.5), font_size=18, color=WHITE),
            Text("Hidden 2", point=(1.3, -2.5), font_size=18, color=WHITE),
            Text("Output", point=(3.9, -2.5), font_size=18, color=WHITE),
        ]
        for lbl in layer_labels:
            self.add(lbl)

        self.wait(0.5)

        # Pulse activation forward across layers
        self.play(FadeIn(layer_labels[0]), run_time=0.5)
        self.call(network.set_layer_activation, 0, [0.9, 0.2, 0.8])
        self.wait(0.6)

        self.call(network.set_layer_activation, 1, [0.7, 0.95, 0.4, 0.85])
        self.wait(0.6)

        self.call(network.set_layer_activation, 2, [0.6, 0.3, 0.9, 0.75])
        self.wait(0.6)

        self.call(network.set_layer_activation, 3, [0.15, 0.98])
        res_label = Text("Classification: Class 1 (98% confidence)", point=(0.0, -3.2), font_size=20, color=GREEN)
        self.play(FadeIn(res_label), run_time=0.8)
        self.wait(1.0)


class GradientDescentOptimizationScene(Scene):
    """Gradient descent on the loss L(x, y) = (x - 1)^2 / 4 + (y - 0.5)^2."""

    MINIMUM = (1.0, 0.5)
    LEARNING_RATE = 0.8
    START = (-3.5, 2.3)
    NUM_STEPS = 12

    @classmethod
    def loss(cls, x: float, y: float) -> float:
        return (x - cls.MINIMUM[0]) ** 2 / 4.0 + (y - cls.MINIMUM[1]) ** 2

    @classmethod
    def gradient(cls, x: float, y: float) -> Tuple[float, float]:
        return (x - cls.MINIMUM[0]) / 2.0, 2.0 * (y - cls.MINIMUM[1])

    @classmethod
    def descend(cls) -> List[Tuple[float, float]]:
        """The start and every point after it: w_(t+1) = w_t - eta * Grad(Loss)."""
        path = [cls.START]
        for _ in range(cls.NUM_STEPS):
            x, y = path[-1]
            dx, dy = cls.gradient(x, y)
            path.append((x - cls.LEARNING_RATE * dx, y - cls.LEARNING_RATE * dy))
        return path

    def construct(self) -> None:
        title = Text("Gradient Descent: Minimizing Cost Function", point=(0.0, 3.4), font_size=24, color=WHITE)
        formula = MathLabel("w_(t+1) = w_t - eta * Grad(Loss)", point=(0.0, 2.8), color=YELLOW)

        plane = NumberPlane()
        self.add(plane, title, formula)

        # Lines of equal loss are ellipses, twice as wide as high
        for r in [0.3, 0.7, 1.2, 1.8, 2.5]:
            contour = ParametricCurve(
                lambda t, r=r: (self.MINIMUM[0] + 2.0 * r * np.cos(t), self.MINIMUM[1] + r * np.sin(t)),
                t_range=(0.0, 2.0 * np.pi, 120),
                color="#2a3c54",
                stroke_width=1.5
            )
            self.add(contour)

        target_star = Dot(point=self.MINIMUM, radius=0.1, color=GREEN)
        target_label = MathLabel("Global Minimum", point=(self.MINIMUM[0] + 1.3, self.MINIMUM[1] + 0.45), color=GREEN, font_size=20)
        self.add(target_star, target_label)

        steps = self.descend()
        agent = Dot(point=steps[0], radius=0.12, color=RED, z_index=2)
        loss_label = MathLabel(f"Step 0: Loss = {self.loss(*steps[0]):.4f}", point=(0.0, -3.3), color=RED, font_size=22)
        self.add(agent, loss_label)
        self.wait(0.5)

        # Animate descent trajectory
        for i, (p_start, p_end) in enumerate(zip(steps, steps[1:]), start=1):
            step_line = Line(start=p_start, end=p_end, color=YELLOW, stroke_width=2.5)
            self.play(
                Create(step_line),
                Shift(agent, vector=(p_end[0] - p_start[0], p_end[1] - p_start[1])),
                run_time=0.3
            )
            self.call(loss_label.set_text, f"Step {i}: Loss = {self.loss(*p_end):.4f}")
        self.wait(1.0)
