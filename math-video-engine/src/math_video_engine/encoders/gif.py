"""Animated GIF encoder using Pillow."""

from __future__ import annotations
import os
from typing import Sequence, Iterator, List, Union
from PIL import Image

# GIF stores how long a frame is shown in hundredths of a second, and viewers slow down frames
# that are shown for less than two of them.
MAX_GIF_FPS = 50


def frame_durations(count: int, fps: float, unit_ms: int) -> List[int]:
    """Milliseconds to show each of count frames, in multiples of unit_ms.

    Each frame is rounded so that the end of it is as close as possible to its exact time, which
    keeps the length of the whole animation right.
    """
    ends = [int(round(i * 1000.0 / (fps * unit_ms))) for i in range(count + 1)]
    return [(end - start) * unit_ms for start, end in zip(ends, ends[1:])]


def encode_gif(
    frames: Union[Sequence[Image.Image], Iterator[Image.Image]],
    output_path: str,
    fps: int = 30,
    optimize: bool = True,
) -> str:
    """Encode an image sequence into an animated GIF file.

    Above 50 frames per second only as many frames are kept as GIF can show.
    """
    if fps <= 0:
        raise ValueError("fps must be positive.")
    shown_fps = min(fps, MAX_GIF_FPS)

    # Each frame is reduced to a palette as it arrives: the full frames of a video do not fit
    # into memory
    paletted_frames = []
    for index, frame in enumerate(frames):
        if index * shown_fps // fps >= len(paletted_frames):
            paletted_frames.append(
                frame.convert("RGB").quantize(colors=256, method=Image.Quantize.MEDIANCUT)
            )
    if not paletted_frames:
        raise ValueError("Cannot encode empty frame sequence into GIF.")

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    paletted_frames[0].save(
        output_path,
        format="GIF",
        save_all=True,
        append_images=paletted_frames[1:],
        duration=frame_durations(len(paletted_frames), shown_fps, unit_ms=10),
        loop=0,
        optimize=optimize,
    )
    return output_path
