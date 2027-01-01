"""Animation base classes and core transitions."""

from __future__ import annotations
from typing import List, Optional, Tuple
from math_video_engine.objects.base import MObject, VGroup
from math_video_engine.easing import smooth, RateFunc


def family(mobject: MObject) -> List[MObject]:
    """The object itself and, for groups, everything inside it."""
    members = [mobject]
    if isinstance(mobject, VGroup):
        for sub in mobject.submobjects:
            members.extend(family(sub))
    return members


def opacities(mobject: MObject) -> List[Tuple[MObject, float, float]]:
    """(object, stroke opacity, fill opacity) for the object and everything inside it."""
    return [(m, m.stroke_opacity, m.fill_opacity) for m in family(mobject)]


def set_opacities(state: List[Tuple[MObject, float, float]], factor: float) -> None:
    """Set each object of an opacities() list to factor times its recorded opacities."""
    for m, stroke, fill in state:
        m.stroke_opacity = stroke * factor
        m.fill_opacity = fill * factor


class Animation:
    """Base class defining an animation applied to a MObject over time."""

    def __init__(
        self,
        mobject: MObject,
        run_time: float = 1.0,
        rate_func: RateFunc = smooth,
    ):
        if run_time <= 0.0:
            raise ValueError("Animation run_time must be strictly positive.")
        self.mobject = mobject
        self.run_time = float(run_time)
        self.rate_func = rate_func
        self.starting_mobject: Optional[MObject] = None

    def begin(self) -> None:
        """Capture the initial state of the mobject prior to animation start."""
        self.starting_mobject = self.mobject.copy()

    def update(self, raw_alpha: float) -> None:
        """Apply interpolated animation progress."""
        alpha = self.rate_func(max(0.0, min(1.0, raw_alpha)))
        self.interpolate(alpha)

    def interpolate(self, alpha: float) -> None:
        """Set the visual state at progress alpha. Subclasses must implement it."""
        raise NotImplementedError("Subclasses must implement interpolate().")

    def finish(self) -> None:
        """Ensure the animation settles exactly in its final state."""
        self.update(1.0)


class Wait(Animation):
    """Null animation representing a pause in the timeline."""

    def __init__(self, run_time: float = 1.0):
        dummy_mobject = MObject()
        dummy_mobject.visible = False
        super().__init__(mobject=dummy_mobject, run_time=run_time, rate_func=lambda t: t)

    def interpolate(self, alpha: float) -> None:
        """A pause changes nothing."""


class FadeIn(Animation):
    """Fade an object, or everything in a group, into view from opacity 0 to its own opacity."""

    def __init__(self, mobject: MObject, run_time: float = 1.0, rate_func: RateFunc = smooth):
        super().__init__(mobject=mobject, run_time=run_time, rate_func=rate_func)
        self.target_opacities = opacities(mobject)

    def begin(self) -> None:
        super().begin()
        set_opacities(self.target_opacities, 0.0)
        self.mobject.visible = True

    def interpolate(self, alpha: float) -> None:
        set_opacities(self.target_opacities, alpha)


class FadeOut(Animation):
    """Fade an object, or everything in a group, out of view by ramping its opacity to 0."""

    def __init__(self, mobject: MObject, run_time: float = 1.0, rate_func: RateFunc = smooth):
        super().__init__(mobject=mobject, run_time=run_time, rate_func=rate_func)
        self.start_opacities = opacities(mobject)

    def begin(self) -> None:
        super().begin()
        # The opacity may have changed since the animation was created
        self.start_opacities = opacities(self.mobject)

    def interpolate(self, alpha: float) -> None:
        set_opacities(self.start_opacities, 1.0 - alpha)

    def finish(self) -> None:
        super().finish()
        self.mobject.visible = False
