"""Base Scene architecture for mathematical animations."""

from __future__ import annotations
from typing import Any, Callable, List, Optional, Iterator, Tuple
from PIL import Image

from math_video_engine.config import RenderConfig
from math_video_engine.camera import Camera
from math_video_engine.renderer import Renderer
from math_video_engine.objects.base import MObject
from math_video_engine.animations.base import Animation, Wait
from math_video_engine.timeline import Timeline, TimelineSegment


class Scene:
    """Base class for all mathematical video scenes.

    ``construct()`` runs once, before the first frame. What it asks for is therefore recorded
    at the current end of the timeline and carried out during playback: an object that is added
    or played after three seconds appears after three seconds, and ``call()`` does the same for
    any other change, such as a new text on a label.
    """

    def __init__(self, config: Optional[RenderConfig] = None):
        self.config = config or RenderConfig.from_preset("720p")
        self.camera = Camera(
            pixel_width=self.config.width,
            pixel_height=self.config.height,
            frame_width=self.config.frame_width,
            frame_height=self.config.frame_height,
        )
        self.renderer = Renderer(self.camera, self.config)
        self._is_constructed = False
        self._playback_started = False
        self._clear()

    def _clear(self) -> None:
        # During construct(): the objects on the canvas at the end of the timeline so far.
        # During playback: the objects on the canvas now.
        self.mobjects: List[MObject] = []
        self.timeline = Timeline()
        # (index of the segment it comes before, change to make)
        self._events: List[Tuple[int, Callable[[], None]]] = []

    def setup(self) -> None:
        """Lifecycle hook called immediately before construct."""

    def construct(self) -> None:
        """Primary method to define objects and animations. Must be overridden by subclasses."""
        raise NotImplementedError("Subclasses must implement construct().")

    def _schedule(self, change: Callable[[], None]) -> None:
        self._events.append((len(self.timeline.segments), change))

    def _put(self, mobject: MObject) -> None:
        if not any(m is mobject for m in self.mobjects):
            self.mobjects.append(mobject)

    def _take(self, mobject: MObject) -> None:
        self.mobjects = [m for m in self.mobjects if m is not mobject]

    def add(self, *mobjects: MObject) -> Scene:
        """Put objects on the canvas from this point of the timeline on."""
        for m in mobjects:
            self._put(m)
            self._schedule(lambda m=m: self._put(m))
        return self

    def remove(self, *mobjects: MObject) -> Scene:
        """Take objects off the canvas from this point of the timeline on."""
        for m in mobjects:
            self._take(m)
            self._schedule(lambda m=m: self._take(m))
        return self

    def call(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> Scene:
        """Call ``func(*args, **kwargs)`` when playback reaches this point of the timeline."""
        self._schedule(lambda: func(*args, **kwargs))
        return self

    def play(self, *animations: Animation, run_time: Optional[float] = None) -> None:
        """Schedule one or more simultaneous animations onto the timeline."""
        # An animated object that is not on the canvas yet enters it with its animation
        for anim in animations:
            if anim.mobject.visible and not any(m is anim.mobject for m in self.mobjects):
                self.add(anim.mobject)
        self.timeline.add_segment(animations, run_time=run_time)

    def wait(self, duration: float = 1.0) -> None:
        """Schedule a static pause in the timeline."""
        self.timeline.add_segment([Wait(run_time=duration)], run_time=duration)

    def prepare(self) -> None:
        """Construct scene if not already built."""
        if not self._is_constructed:
            self.setup()
            self.construct()
            self._is_constructed = True

    def get_total_duration(self) -> float:
        """Return total running time of the scene in seconds."""
        self.prepare()
        return self.timeline.get_total_duration()

    def _run_events(self, segment_index: int) -> None:
        for index, change in self._events:
            if index == segment_index:
                change()

    def generate_frames(self, fps: Optional[int] = None) -> Iterator[Image.Image]:
        """Generator yielding PIL Image frames at the requested frame rate.

        Playback changes the objects of the scene, so a second call constructs the scene anew.
        """
        if self._playback_started:
            self._clear()
            self._is_constructed = False
        self.prepare()
        self._playback_started = True

        frame_rate = fps or self.config.fps
        segments = self.timeline.segments
        total_frames = max(1, int(round(self.timeline.get_total_duration() * frame_rate)))

        # Rewind: the canvas starts empty and is filled again by the recorded changes
        self.mobjects = []
        current_segment_idx = 0
        active_segment: Optional[TimelineSegment] = None
        self._run_events(0)
        if segments:
            active_segment = segments[0]
            for anim in active_segment.animations:
                anim.begin()

        dt = 1.0 / frame_rate

        for frame_idx in range(total_frames):
            current_time = frame_idx / frame_rate

            # Transition between timeline segments
            while (
                active_segment is not None
                and current_time > active_segment.end_time
                and current_segment_idx + 1 < len(segments)
            ):
                for anim in active_segment.animations:
                    anim.finish()
                current_segment_idx += 1
                self._run_events(current_segment_idx)
                active_segment = segments[current_segment_idx]
                for anim in active_segment.animations:
                    anim.begin()

            # Interpolate active segment
            if active_segment is not None:
                seg_time = current_time - active_segment.start_time
                alpha = 1.0 if active_segment.duration <= 0 else seg_time / active_segment.duration
                for anim in active_segment.animations:
                    anim.update(alpha)

            # Apply updaters on all active mobjects
            for m in list(self.mobjects):
                m.update(dt)

            yield self.renderer.render_frame(self.mobjects)

        # Finish final segment
        if active_segment is not None:
            for anim in active_segment.animations:
                anim.finish()
        self._run_events(len(segments))
