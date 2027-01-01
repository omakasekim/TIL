"""Physics and Pure Mathematics Scenes (Pi Collisions and Basel Problem)."""

from __future__ import annotations
import math
from bisect import bisect_right
from typing import List, NamedTuple

from math_video_engine.scenes.base import Scene
from math_video_engine.objects.base import MObject
from math_video_engine.objects.coordinate_plane import NumberPlane
from math_video_engine.objects.geometry import Square, Line, Circle, Dot
from math_video_engine.objects.text import Text, MathLabel
from math_video_engine.animations.base import FadeIn
from math_video_engine.animations.transform import Create
from math_video_engine.colors import BLUE, YELLOW, GREEN, RED, WHITE, GOLD


class Collision(NamedTuple):
    """State of the two blocks at one moment, right after any collision at that moment."""
    time: float
    small_gap: float   # from the wall to the small block
    big_gap: float     # from the wall to the big block, not counting the width of the small one
    small_velocity: float
    big_velocity: float


def colliding_blocks(mass_ratio: float, small_gap: float, big_gap: float, speed: float) -> List[Collision]:
    """Follow a big block that slides towards a small one at rest in front of a wall.

    All collisions are perfectly elastic and there is no friction. The first entry is the start,
    every further one a collision, so there are len(result) - 1 collisions.
    """
    if not 0.0 < small_gap <= big_gap or speed <= 0.0 or mass_ratio <= 0.0:
        raise ValueError("The big block must start beyond the small one and move towards the wall.")
    m, big_m = 1.0, float(mass_ratio)
    t, x1, x2, v1, v2 = 0.0, float(small_gap), float(big_gap), 0.0, -float(speed)
    states = [Collision(t, x1, x2, v1, v2)]
    blocks_next = True
    while True:
        if blocks_next:
            if v1 <= v2:
                return states  # the small block never catches up with the big one again
            dt = (x2 - x1) / (v1 - v2)
            t, x1, x2 = t + dt, x1 + v1 * dt, x2 + v2 * dt
            total = m + big_m
            v1, v2 = (
                ((m - big_m) * v1 + 2.0 * big_m * v2) / total,
                ((big_m - m) * v2 + 2.0 * m * v1) / total,
            )
        else:
            if v1 >= 0.0:
                return states  # the small block never reaches the wall again
            dt = -x1 / v1
            t, x1, x2 = t + dt, 0.0, x2 + v2 * dt
            v1 = -v1
        states.append(Collision(t, x1, x2, v1, v2))
        blocks_next = not blocks_next


class PiCollidingBlocksScene(Scene):
    """Galperin's method: two blocks and a wall, whose elastic collisions count the digits of Pi."""

    MASS_RATIO = 100
    WALL_X = -5.0
    SMALL_SIDE = 0.8
    BIG_SIDE = 1.6

    def construct(self) -> None:
        title = Text("Computing Pi with Colliding Blocks (Galperin's Method)", point=(0.0, 3.4), font_size=24, color=WHITE)
        subtitle = MathLabel("Mass Ratio M/m = 100^d  ==>  Collisions = floor(pi * 10^d)", point=(0.0, 2.8), color=GOLD)
        self.add(title, subtitle)

        # Floor and Left Wall
        floor_y = -1.5
        floor = Line(start=(self.WALL_X, floor_y), end=(6.5, floor_y), color=WHITE, stroke_width=3.5)
        wall = Line(start=(self.WALL_X, floor_y), end=(self.WALL_X, 2.0), color=WHITE, stroke_width=4.5)
        self.add(floor, wall)

        small = Square(side_length=self.SMALL_SIDE, stroke_color=YELLOW, fill_color=YELLOW, fill_opacity=0.4)
        small_label = Text("m = 1", color=YELLOW, font_size=16)
        big = Square(side_length=self.BIG_SIDE, stroke_color=RED, fill_color=RED, fill_opacity=0.4)
        big_label = Text(f"M = {self.MASS_RATIO}", color=RED, font_size=18)
        counter = Text("Collisions: 0", point=(0.0, 1.8), color=GREEN, font_size=26)

        states = colliding_blocks(self.MASS_RATIO, small_gap=2.6, big_gap=5.9, speed=2.0)

        def show(time: float) -> None:
            index = bisect_right([s.time for s in states], time) - 1
            now = states[index]
            dt = time - now.time
            small_x = self.WALL_X + now.small_gap + now.small_velocity * dt + self.SMALL_SIDE / 2.0
            big_x = self.WALL_X + self.SMALL_SIDE + now.big_gap + now.big_velocity * dt + self.BIG_SIDE / 2.0
            small.move_to((small_x, floor_y + self.SMALL_SIDE / 2.0))
            small_label.move_to((small_x, floor_y + self.SMALL_SIDE + 0.25))
            big.move_to((big_x, floor_y + self.BIG_SIDE / 2.0))
            big_label.move_to((big_x, floor_y + self.BIG_SIDE + 0.25))
            counter.set_text(f"Collisions: {index}")

        show(0.0)
        self.add(small, small_label, big, big_label, counter)
        self.wait(0.6)

        elapsed = 0.0

        def slide(_: MObject, dt: float) -> None:
            nonlocal elapsed
            elapsed += dt
            show(elapsed)

        self.call(counter.add_updater, slide)
        self.wait(states[-1].time + 1.0)

        result = Text(
            f"{len(states) - 1} collisions: pi = {math.pi:.4f}..., so floor(pi * 10) = {math.floor(math.pi * 10)}",
            point=(0.0, -2.6), color=GREEN, font_size=22,
        )
        self.play(FadeIn(result), run_time=0.8)
        self.call(counter.clear_updaters)
        self.wait(1.0)


class BaselProblemScene(Scene):
    """Visualizes Euler's solution to the Basel problem: Sum 1/n^2 = pi^2 / 6."""

    def construct(self) -> None:
        title = Text("The Basel Problem: Inverse Square Light and Pi", point=(0.0, 3.4), font_size=24, color=WHITE)
        formula = MathLabel("Sum_(n=1..inf) 1/n^2 = pi^2 / 6 ~ 1.64493", point=(0.0, 2.8), color=GOLD)

        plane = NumberPlane()
        self.add(plane, title, formula)

        # Origin lighthouse
        lighthouse = Dot(point=(0.0, 0.0), radius=0.15, color=YELLOW)
        self.add(lighthouse)

        # Concentric distance circles
        radii = [1.0, 2.0, 3.0, 4.0]
        colors = [YELLOW, GREEN, BLUE, RED]
        for i, (r, col) in enumerate(zip(radii, colors)):
            circle = Circle(radius=r, center=(0.0, 0.0), color=col, stroke_width=2.0)
            dot_pt = Dot(point=(r, 0.0), radius=0.08, color=col)
            label = MathLabel(f"1/{int(r)}^2 = {1.0/(r*r):.2f}", point=(5.6, 1.8 - 0.4 * i), color=col, font_size=22)
            self.play(Create(circle), FadeIn(dot_pt), FadeIn(label), run_time=0.7)

        conclusion = Text("Summing infinite lighthouse brightness yields exactly pi^2 / 6", point=(0.0, -3.2), font_size=20, color=WHITE)
        self.play(FadeIn(conclusion), run_time=1.0)
        self.wait(1.0)
