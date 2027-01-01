"""Linear transformation and matrix animations."""

from __future__ import annotations
import numpy as np
from typing import Sequence
from math_video_engine.animations.base import Animation, family
from math_video_engine.objects.base import MObject, VGroup
from math_video_engine.objects.function_graph import ParametricCurve
from math_video_engine.objects.geometry import Dot, Line, Polygon
from math_video_engine.objects.text import Text
from math_video_engine.objects.vector import Vector
from math_video_engine.easing import smooth, RateFunc


class ApplyMatrix(Animation):
    """Smoothly apply a 2x2 linear transformation matrix to an object, a group or a grid."""

    def __init__(
        self,
        mobject: MObject,
        matrix: Sequence[Sequence[float]],
        run_time: float = 2.0,
        rate_func: RateFunc = smooth,
    ):
        super().__init__(mobject=mobject, run_time=run_time, rate_func=rate_func)
        self.target_matrix = np.array(matrix, dtype=float)
        if self.target_matrix.shape != (2, 2):
            raise ValueError(f"Matrix must have shape (2, 2), got {self.target_matrix.shape}")
        for m in family(mobject):
            if not isinstance(m, (VGroup, Line, Polygon, ParametricCurve, Dot, Text)):
                raise TypeError(
                    f"ApplyMatrix cannot be applied to a {type(m).__name__}, which would not keep its "
                    "shape; draw it as a ParametricCurve instead."
                )
        self.identity = np.eye(2, dtype=float)

    def begin(self) -> None:
        super().begin()
        self.start_snapshot = self.mobject.copy()

    def interpolate(self, alpha: float) -> None:
        # Interpolated matrix: (1 - alpha)*I + alpha*M
        mat = (1.0 - alpha) * self.identity + alpha * self.target_matrix
        for before, now in zip(family(self.start_snapshot), family(self.mobject)):
            if isinstance(now, Line):
                now.start = before.start @ mat.T
                now.end = before.end @ mat.T
                if isinstance(now, Vector):
                    now.coords = now.end - now.start
            elif isinstance(now, Polygon):
                now.vertices = before.vertices @ mat.T
            elif isinstance(now, ParametricCurve):
                now.points = before.points @ mat.T
            elif isinstance(now, (Dot, Text)):
                now.point = before.point @ mat.T
