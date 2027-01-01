"""Creation and transformation morph animations."""

from __future__ import annotations
import numpy as np
from typing import Callable, List, Optional, Union
from math_video_engine.animations.base import Animation, family, opacities, set_opacities
from math_video_engine.colors import interpolate_color
from math_video_engine.objects.base import MObject, VGroup
from math_video_engine.objects.geometry import Arc, Line, Polygon, Circle, Dot
from math_video_engine.objects.function_graph import ParametricCurve
from math_video_engine.objects.text import Text
from math_video_engine.easing import smooth, RateFunc


class Create(Animation):
    """Draw a mathematical object into the scene over time.

    Lines grow from their start, arcs and curves are traced, everything else fades in. A group
    does this for all of its members at once.
    """

    def begin(self) -> None:
        super().begin()
        self.mobject.visible = True
        self._parts = [self._part(m) for m in family(self.mobject) if not isinstance(m, VGroup)]
        for draw in self._parts:
            draw(0.0)

    @staticmethod
    def _part(m: MObject) -> Callable[[float], None]:
        """Return a function that shows the share alpha of one object."""
        if isinstance(m, Line):
            start, end = m.start.copy(), m.end.copy()

            def grow(alpha: float) -> None:
                m.end = end.copy() if alpha >= 1.0 else start + alpha * (end - start)
            return grow

        if isinstance(m, Arc):
            angle = m.angle

            def sweep(alpha: float) -> None:
                m.angle = alpha * angle
            return sweep

        if isinstance(m, ParametricCurve):
            points = m.points.copy()

            def trace(alpha: float) -> None:
                m.points = points[:max(1, int(round(alpha * len(points))))].copy()
            return trace

        state = opacities(m)
        return lambda alpha: set_opacities(state, alpha)

    def interpolate(self, alpha: float) -> None:
        for draw in self._parts:
            draw(alpha)


# The kinds of object that can turn into one another
_KINDS = (Line, Arc, ParametricCurve, Polygon, Dot, Circle, Text, VGroup)


def _kind(m: MObject) -> type:
    for kind in _KINDS:
        if isinstance(m, kind):
            return kind
    raise TypeError(f"Transform does not know how to morph a {type(m).__name__}.")


def _resample(points: np.ndarray, count: int) -> np.ndarray:
    """Spread count points evenly over the indices of a list of points."""
    old = np.linspace(0.0, 1.0, len(points))
    new = np.linspace(0.0, 1.0, count)
    return np.column_stack([np.interp(new, old, points[:, axis]) for axis in (0, 1)])


def _resample_outline(vertices: np.ndarray, count: int) -> np.ndarray:
    """Place count vertices on a closed outline, equally far apart along it."""
    closed = np.vstack([vertices, vertices[:1]])
    steps = np.linalg.norm(np.diff(closed, axis=0), axis=1)
    along = np.concatenate([[0.0], np.cumsum(steps)])
    if along[-1] == 0.0:
        return np.repeat(vertices[:1], count, axis=0)
    wanted = np.linspace(0.0, along[-1], count, endpoint=False)
    return np.column_stack([np.interp(wanted, along, closed[:, axis]) for axis in (0, 1)])


class _Morph:
    """Turns one object that is not a group into another one of the same kind."""

    def __init__(self, source: MObject, target: MObject):
        self.mobject = source
        self.a = source.copy()
        self.b = target.copy()
        self.kind = _kind(source)
        if _kind(target) is not self.kind:
            raise TypeError(
                f"Transform cannot morph a {type(source).__name__} into a {type(target).__name__}; "
                "use FadeOut and FadeIn instead."
            )
        if self.kind is ParametricCurve:
            count = max(len(self.a.points), len(self.b.points))
            self.points_a = _resample(self.a.points, count)
            self.points_b = _resample(self.b.points, count)
        elif self.kind is Polygon:
            if len(self.a.vertices) == len(self.b.vertices):
                self.points_a, self.points_b = self.a.vertices, self.b.vertices
            else:
                count = 4 * max(len(self.a.vertices), len(self.b.vertices))
                self.points_a = _resample_outline(self.a.vertices, count)
                self.points_b = _resample_outline(self.b.vertices, count)

    def interpolate(self, alpha: float) -> None:
        m, a, b = self.mobject, self.a, self.b

        def mix(x, y):
            return (1.0 - alpha) * x + alpha * y

        m.stroke_color = interpolate_color(a.stroke_color, b.stroke_color, alpha)
        m.stroke_width = mix(a.stroke_width, b.stroke_width)
        m.stroke_opacity = mix(a.stroke_opacity, b.stroke_opacity)
        m.fill_opacity = mix(a.fill_opacity, b.fill_opacity)
        if a.fill_color is not None and b.fill_color is not None:
            m.fill_color = interpolate_color(a.fill_color, b.fill_color, alpha)
        else:
            m.fill_color = a.fill_color if b.fill_color is None else b.fill_color

        if self.kind is Line:
            m.start, m.end = mix(a.start, b.start), mix(a.end, b.end)
        elif self.kind is Arc:
            m.center = mix(a.center, b.center)
            m.radius = mix(a.radius, b.radius)
            m.start_angle = mix(a.start_angle, b.start_angle)
            m.angle = mix(a.angle, b.angle)
        elif self.kind is ParametricCurve:
            m.points = b.points.copy() if alpha >= 1.0 else mix(self.points_a, self.points_b)
        elif self.kind is Polygon:
            m.vertices = b.vertices.copy() if alpha >= 1.0 else mix(self.points_a, self.points_b)
        elif self.kind is Dot:
            m.point, m.radius = mix(a.point, b.point), mix(a.radius, b.radius)
        elif self.kind is Circle:
            m.center, m.radius = mix(a.center, b.center), mix(a.radius, b.radius)
        elif self.kind is Text:
            m.point = mix(a.point, b.point)
            if a.text == b.text:
                m.font_size = mix(a.font_size, b.font_size)
            else:
                # Letters do not morph: the old text fades out, then the new one fades in
                shown = a if alpha < 0.5 else b
                m.text, m.font_size, m.alignment = shown.text, shown.font_size, shown.alignment
                m.stroke_color = shown.stroke_color
                m.stroke_opacity = shown.stroke_opacity * abs(1.0 - 2.0 * alpha)


class _GroupMorph:
    """Turns one group into another: member by member if they match, otherwise as a dissolve."""

    def __init__(self, source: VGroup, target: VGroup):
        self.mobject = source
        self.parts: Optional[List[Union[_Morph, "_GroupMorph"]]] = None
        pairs = list(zip(source.submobjects, target.submobjects))
        if len(source) == len(target) and all(_kind(a) is _kind(b) for a, b in pairs):
            self.parts = [_morph(a, b) for a, b in pairs]
            return
        self.old = list(source.submobjects)
        self.new = [m.copy() for m in target.submobjects]
        self.old_opacities = [state for m in self.old for state in opacities(m)]
        self.new_opacities = [state for m in self.new for state in opacities(m)]

    def interpolate(self, alpha: float) -> None:
        if self.parts is not None:
            for part in self.parts:
                part.interpolate(alpha)
            return
        set_opacities(self.old_opacities, 1.0 - alpha)
        set_opacities(self.new_opacities, alpha)
        self.mobject.submobjects = self.new if alpha >= 1.0 else self.old + self.new


def _morph(source: MObject, target: MObject) -> Union[_Morph, _GroupMorph]:
    if isinstance(source, VGroup) and isinstance(target, VGroup):
        return _GroupMorph(source, target)
    return _Morph(source, target)


class Transform(Animation):
    """Morph one mathematical object into another of the same kind.

    Shape, position, colour, width and opacity go from those of the source to those of the
    target. The object on the canvas stays the source; the target itself is not changed. Two
    groups whose members do not match one to one dissolve into each other.
    """

    def __init__(self, source: MObject, target: MObject, run_time: float = 1.0, rate_func: RateFunc = smooth):
        super().__init__(mobject=source, run_time=run_time, rate_func=rate_func)
        if _kind(source) is not _kind(target):
            raise TypeError(
                f"Transform cannot morph a {type(source).__name__} into a {type(target).__name__}; "
                "use FadeOut and FadeIn instead."
            )
        self.target = target

    def begin(self) -> None:
        super().begin()
        self._morph = _morph(self.mobject, self.target)

    def interpolate(self, alpha: float) -> None:
        self._morph.interpolate(alpha)
