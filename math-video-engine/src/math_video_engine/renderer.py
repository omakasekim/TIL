"""2D Canvas Renderer using Pillow and NumPy."""

from __future__ import annotations
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont
from typing import List, Optional, Sequence, Tuple

from math_video_engine.camera import Camera
from math_video_engine.config import RenderConfig
from math_video_engine.colors import hex_to_rgba, hex_to_rgb
from math_video_engine.objects.base import MObject, VGroup
from math_video_engine.objects.coordinate_plane import NumberLine
from math_video_engine.objects.geometry import Dot, Line, Arrow, Polygon, Circle, Arc
from math_video_engine.objects.function_graph import ParametricCurve
from math_video_engine.objects.text import Text

Pixel = Tuple[int, int]

# Line widths and font sizes are given in pixels of a frame of this height
REFERENCE_HEIGHT = 720


@lru_cache(maxsize=256)
def _font(size: float) -> ImageFont.FreeTypeFont:
    return ImageFont.load_default(size=size)


class Renderer:
    """Renders scenes of MObjects to raster images using Camera projections."""

    def __init__(self, camera: Camera, config: RenderConfig):
        self.camera = camera
        self.config = config
        self.pixel_scale = config.height / REFERENCE_HEIGHT

    def flatten_mobjects(self, mobjects: Sequence[MObject]) -> List[MObject]:
        """Recursively flatten VGroup hierarchies and sort by z_index."""
        flat: List[MObject] = []
        for m in mobjects:
            if not m.visible:
                continue
            if isinstance(m, VGroup):
                flat.extend(self.flatten_mobjects(m.submobjects))
            else:
                flat.append(m)
        flat.sort(key=lambda obj: obj.z_index)
        return flat

    def render_frame(self, mobjects: Sequence[MObject]) -> Image.Image:
        """Render a single frame containing mobjects into a PIL RGBA Image."""
        # Drawing in RGBA mode on an RGB canvas blends translucent colors with what is below
        canvas = Image.new("RGB", (self.config.width, self.config.height), hex_to_rgb(self.config.background_color))
        draw = ImageDraw.Draw(canvas, "RGBA")
        for m in self.flatten_mobjects(mobjects):
            self._draw_mobject(m, draw, canvas)
        return canvas.convert("RGBA")

    def _draw_mobject(self, m: MObject, draw: ImageDraw.ImageDraw, canvas: Image.Image) -> None:
        if isinstance(m, NumberLine):
            for tick in m.get_tick_marks():
                self._draw_line(tick, draw, canvas)
            self._draw_line(m, draw, canvas)
        elif isinstance(m, Line):
            self._draw_line(m, draw, canvas)
        elif isinstance(m, Polygon):
            self._draw_polygon(m, draw)
        elif isinstance(m, Dot):
            self._draw_dot(m, draw)
        elif isinstance(m, Circle):
            self._draw_circle(m, draw)
        elif isinstance(m, Arc):
            self._draw_path(m, m.get_points(), draw, canvas)
        elif isinstance(m, ParametricCurve):
            self._draw_path(m, m.points, draw, canvas)
        elif isinstance(m, Text):
            self._draw_text(m, draw)

    def _pixel_width(self, stroke_width: float) -> int:
        return max(1, int(round(stroke_width * self.pixel_scale)))

    def _draw_line(self, line: Line, draw: ImageDraw.ImageDraw, canvas: Image.Image) -> None:
        if line.get_length() == 0.0:
            return
        tip = None
        if isinstance(line, Arrow):
            tip = [self.camera.world_to_pixel(p) for p in line.get_tip_points()]
        self._draw_path(line, [line.start, line.end], draw, canvas, tip)

    def _draw_path(
        self,
        m: MObject,
        points: Sequence[Sequence[float]],
        draw: ImageDraw.ImageDraw,
        canvas: Image.Image,
        tip: Optional[List[Pixel]] = None,
    ) -> None:
        """Draw connected segments, and an arrow tip, as one shape in the stroke color."""
        if len(points) < 2 or m.stroke_width <= 0 or m.stroke_opacity <= 0:
            return
        pixels = [self.camera.world_to_pixel(p) for p in points]
        width = self._pixel_width(m.stroke_width)
        rgba = hex_to_rgba(m.stroke_color, m.stroke_opacity)

        def paint(target: ImageDraw.ImageDraw, color) -> None:
            target.line(pixels, fill=color, width=width, joint="curve" if len(pixels) > 2 else None)
            if tip is not None:
                target.polygon(tip, fill=color, outline=color)

        if rgba[3] == 255 or (len(pixels) == 2 and tip is None):
            paint(draw, rgba)
            return
        # Segments overlap where they meet. Painted one by one, a translucent color would be
        # stronger there, so the shape is painted once into a mask.
        mask = Image.new("L", canvas.size, 0)
        paint(ImageDraw.Draw(mask), rgba[3])
        box = mask.getbbox()
        if box is not None:
            canvas.paste(rgba[:3], box, mask.crop(box))

    def _draw_polygon(self, poly: Polygon, draw: ImageDraw.ImageDraw) -> None:
        if len(poly.vertices) < 3:
            return
        px_verts = [self.camera.world_to_pixel(v) for v in poly.vertices]

        # Fill
        if poly.fill_color is not None and poly.fill_opacity > 0:
            fill_rgba = hex_to_rgba(poly.fill_color, poly.fill_opacity)
            draw.polygon(px_verts, fill=fill_rgba)

        # Stroke outline
        if poly.stroke_width > 0 and poly.stroke_opacity > 0:
            stroke_rgba = hex_to_rgba(poly.stroke_color, poly.stroke_opacity)
            draw.polygon(px_verts, outline=stroke_rgba, width=self._pixel_width(poly.stroke_width))

    def _disc(self, center: Sequence[float], radius: float) -> List[float]:
        px, py = self.camera.world_to_pixel(center)
        r_px = max(1.0, self.camera.world_distance_to_pixels(radius))
        return [px - r_px, py - r_px, px + r_px, py + r_px]

    def _draw_dot(self, dot: Dot, draw: ImageDraw.ImageDraw) -> None:
        if dot.fill_opacity > 0:
            fill_rgba = hex_to_rgba(dot.fill_color or dot.stroke_color, dot.fill_opacity)
            draw.ellipse(self._disc(dot.point, dot.radius), fill=fill_rgba)

    def _draw_circle(self, circle: Circle, draw: ImageDraw.ImageDraw) -> None:
        bbox = self._disc(circle.center, circle.radius)

        # Fill
        if circle.fill_color is not None and circle.fill_opacity > 0:
            fill_rgba = hex_to_rgba(circle.fill_color, circle.fill_opacity)
            draw.ellipse(bbox, fill=fill_rgba)

        # Stroke
        if circle.stroke_width > 0 and circle.stroke_opacity > 0:
            stroke_rgba = hex_to_rgba(circle.stroke_color, circle.stroke_opacity)
            draw.ellipse(bbox, outline=stroke_rgba, width=self._pixel_width(circle.stroke_width))

    def _draw_text(self, text: Text, draw: ImageDraw.ImageDraw) -> None:
        if not text.text or text.stroke_opacity <= 0 or text.font_size <= 0:
            return
        px, py = self.camera.world_to_pixel(text.point)
        font = _font(max(1.0, text.font_size * self.pixel_scale))
        rgba = hex_to_rgba(text.stroke_color, text.stroke_opacity)
        anchor = {"left": "lm", "right": "rm"}.get(text.alignment, "mm")
        # A thin edge in the background color keeps letters readable on top of axes and curves
        draw.text(
            (px, py), text.text, fill=rgba, font=font, anchor=anchor,
            stroke_width=self._pixel_width(2.0),
            stroke_fill=hex_to_rgba(self.config.background_color, text.stroke_opacity),
        )
