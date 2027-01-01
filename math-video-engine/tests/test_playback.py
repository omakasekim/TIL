"""What a viewer sees at which moment, and that every animation changes what it should."""

import math

import numpy as np
import pytest
from PIL import ImageChops

from math_video_engine.animations.base import Animation, FadeIn, FadeOut
from math_video_engine.animations.matrix import ApplyMatrix
from math_video_engine.animations.transform import Create, Transform
from math_video_engine.config import RenderConfig
from math_video_engine.objects.base import VGroup
from math_video_engine.objects.coordinate_plane import NumberLine, NumberPlane
from math_video_engine.objects.function_graph import FunctionGraph, RiemannRectangles
from math_video_engine.objects.geometry import Arc, Arrow, Circle, Dot, Line, Polygon, Rectangle, Square
from math_video_engine.objects.text import Text
from math_video_engine.scenes import SCENE_REGISTRY
from math_video_engine.scenes.base import Scene

PREVIEW = RenderConfig.from_preset("preview", fps=10)


def play_scene(construct, config=PREVIEW):
    """Play a scene and return, for every frame, the objects on the canvas and the picture."""
    class Recorded(Scene):
        pass

    Recorded.construct = construct
    scene = Recorded(config=config)
    frames = []
    for frame in scene.generate_frames():
        frames.append((list(scene.mobjects), frame))
    return frames


def test_objects_appear_when_they_are_added_and_not_before():
    first, second, third = Dot(color="#FF0000"), Dot(point=(2, 0)), Line()

    def construct(self):
        self.add(first)
        self.wait(1.0)
        self.add(second)
        self.wait(1.0)
        self.play(Create(third), run_time=1.0)
        self.remove(first)
        self.wait(1.0)

    frames = play_scene(construct)
    assert frames[5][0] == [first]
    assert frames[15][0] == [first, second]
    assert frames[25][0] == [first, second, third]
    assert frames[35][0] == [second, third]


def test_call_changes_an_object_at_its_moment():
    label = Text("before")
    seen = []

    class Recorded(Scene):
        def construct(self):
            self.add(label)
            self.wait(1.0)
            self.call(label.set_text, "after")
            self.wait(1.0)

    for _ in Recorded(config=PREVIEW).generate_frames():
        seen.append(label.text)
    assert seen[5] == "before"
    assert seen[15] == "after"


def test_removed_objects_were_shown_before_they_were_removed():
    dot = Dot(radius=1.0, color="#FF0000")

    def construct(self):
        self.play(FadeIn(dot), run_time=0.5)
        self.wait(0.5)
        self.remove(dot)
        self.wait(0.5)

    frames = play_scene(construct)
    center = (PREVIEW.width // 2, PREVIEW.height // 2)
    assert frames[8][1].getpixel(center) == (255, 0, 0, 255)
    assert frames[13][1].getpixel(center) == (0x0F, 0x14, 0x1D, 255)


@pytest.mark.parametrize("name", list(SCENE_REGISTRY))
def test_scene_changes_over_time_and_replays_the_same(name):
    config = RenderConfig.from_preset("preview", fps=2)
    scene = SCENE_REGISTRY[name](config=config)
    frames = list(scene.generate_frames())
    pictures = {frame.tobytes() for frame in frames}
    assert len(pictures) >= 4, "a video, not a still picture"
    again = list(scene.generate_frames())
    assert [f.tobytes() for f in again] == [f.tobytes() for f in frames]


def test_fades_and_create_reach_into_groups():
    for animation in (FadeIn, Create):
        group = VGroup(Square(fill_color="#FFFFFF", fill_opacity=0.5), VGroup(Dot()))
        anim = animation(group)
        anim.begin()
        anim.update(0.0)
        assert group[0].fill_opacity == 0.0
        assert group[1][0].fill_opacity == 0.0
        anim.finish()
        assert group[0].fill_opacity == 0.5
        assert group[1][0].fill_opacity == 1.0
    fade = FadeOut(group)
    fade.begin()
    fade.update(1.0)
    assert group[0].stroke_opacity == 0.0
    assert group[1][0].fill_opacity == 0.0


def run(animation: Animation, alpha: float) -> None:
    animation.rate_func = lambda t: t
    animation.begin()
    animation.update(alpha)


def test_transform_turns_one_curve_into_the_other():
    source = FunctionGraph(np.sin, x_range=(0.0, 2.0, 50))
    target = FunctionGraph(lambda x: x * x, x_range=(0.0, 2.0, 80))
    anim = Transform(source, target)
    run(anim, 0.5)
    at_half = source.points[np.argmin(abs(source.points[:, 0] - 1.0))]
    assert at_half[1] == pytest.approx((math.sin(1.0) + 1.0) / 2.0, abs=0.03)
    anim.finish()
    np.testing.assert_allclose(source.points, target.points)
    assert source.stroke_color == target.stroke_color


@pytest.mark.parametrize("source,target,shape", [
    (Line((0, 0), (1, 0)), Line((3, 3), (5, 1)), lambda m: [m.start, m.end]),
    (Square(side_length=1.0), Rectangle(width=4.0, height=2.0, center=(1, 1)), lambda m: m.vertices),
    (Polygon([(0, 0), (2, 0), (0, 2)]), Square(side_length=3.0), lambda m: m.vertices),
    (Circle(radius=1.0), Circle(radius=3.0, center=(2, 1)), lambda m: [*m.center, m.radius]),
    (Dot(radius=0.1), Dot(point=(4, 2), radius=0.5), lambda m: [*m.point, m.radius]),
    (Arc(radius=1.0, angle=1.0), Arc(radius=2.0, start_angle=1.0, angle=3.0, center=(1, 0)), lambda m: m.get_points()),
])
def test_transform_ends_as_the_target(source, target, shape):
    wanted = shape(target.copy())
    anim = Transform(source, target)
    run(anim, 0.3)
    anim.finish()
    np.testing.assert_allclose(shape(source), wanted)
    np.testing.assert_allclose(shape(target), wanted, err_msg="the target must not change")


def test_transform_replaces_text_and_groups_of_another_size():
    label = Text("old", color="#FF0000")
    anim = Transform(label, Text("new", point=(2, 0), color="#00FF00"))
    anim.begin()
    anim.finish()
    assert (label.text, label.stroke_color, label.stroke_opacity) == ("new", "#00FF00", 1.0)

    few = RiemannRectangles(lambda x: x, (0.0, 1.0), num_rectangles=4)
    many = RiemannRectangles(lambda x: x, (0.0, 1.0), num_rectangles=30)
    anim = Transform(few, many)
    run(anim, 0.5)
    assert len(few) == 34
    anim.finish()
    assert len(few) == 30
    assert few[0].fill_opacity == many[0].fill_opacity


def test_transform_refuses_objects_it_cannot_morph():
    with pytest.raises(TypeError, match="Circle into a Line"):
        Transform(Circle(), Line())


def test_apply_matrix_moves_every_object_and_the_ticks_of_a_plane():
    matrix = np.array([[2.0, 1.0], [0.0, 1.5]])
    plane = NumberPlane()
    line = Line((1, 1), (2, 3))
    graph = FunctionGraph(np.sin, x_range=(0.0, 1.0, 5))
    dot = Dot(point=(1, 2))
    group = VGroup(plane, line, graph, dot)
    before = group.copy()
    anim = ApplyMatrix(group, matrix)
    anim.begin()
    anim.finish()
    np.testing.assert_allclose(line.end, matrix @ before[1].end)
    np.testing.assert_allclose(graph.points, before[2].points @ matrix.T)
    np.testing.assert_allclose(dot.point, matrix @ before[3].point)
    for now, old in zip(plane.axes, before[0].axes):
        np.testing.assert_allclose(now.start, matrix @ old.start)
    direct = NumberPlane().apply_matrix(matrix)
    for now, other in zip(plane.axes, direct.axes):
        np.testing.assert_allclose(now.end, other.end)
    with pytest.raises(TypeError, match="Circle"):
        ApplyMatrix(Circle(), matrix)


def test_curves_arcs_and_text_scale_and_rotate():
    graph = FunctionGraph(lambda x: 0.0, x_range=(1.0, 2.0, 5))
    graph.rotate(math.pi / 2.0, about_point=(0, 0)).scale(3.0, about_point=(0, 0))
    np.testing.assert_allclose(graph.points[[0, -1]], [(0, 3), (0, 6)], atol=1e-12)
    arc = Arc(radius=1.0, start_angle=0.0, angle=1.0, center=(1, 0))
    first = arc.get_points()[0]
    arc.rotate(math.pi / 2.0, about_point=(0, 0)).scale(2.0, about_point=(0, 0))
    np.testing.assert_allclose(arc.get_points()[0], 2.0 * np.array([-first[1], first[0]]), atol=1e-12)
    label = Text("x", point=(1, 0), font_size=10).rotate(math.pi, about_point=(0, 0)).scale(2.0, about_point=(0, 0))
    np.testing.assert_allclose(label.point, (-2, 0), atol=1e-12)
    assert label.font_size == 20


def test_number_line_uses_its_unit_and_its_ticks_follow_it():
    line = NumberLine(x_min=0.0, x_max=3.0, unit_size=2.0, tick_frequency=0.5)
    np.testing.assert_allclose(line.end, (6, 0))
    assert len(line.get_tick_marks()) == 7
    line.rotate(math.pi / 2.0, about_point=(0, 0)).shift((1, 0))
    np.testing.assert_allclose([t.get_center() for t in line.get_tick_marks()][1], (1, 1), atol=1e-12)


def render(mobjects, preset="720p"):
    class Still(Scene):
        def construct(self):
            self.add(*mobjects)
            self.wait(0.1)

    return next(Still(config=RenderConfig.from_preset(preset, fps=10)).generate_frames())


def test_translucent_shapes_blend_with_what_is_below():
    below = Rectangle(width=4, height=4, stroke_width=0, fill_color="#FF0000", fill_opacity=1.0)
    above = Rectangle(width=2, height=2, stroke_width=0, fill_color="#0000FF", fill_opacity=0.5)
    r, g, b, a = render([below, above]).getpixel((640, 360))
    assert (r, g, b, a) == (pytest.approx(128, abs=2), 0, pytest.approx(128, abs=2), 255)


def test_translucent_curve_has_one_color():
    curve = FunctionGraph(lambda x: 0.0, x_range=(-3.0, 3.0, 50), color="#FFFFFF", stroke_width=20, stroke_opacity=0.5)
    frame = render([curve])
    colors = {frame.getpixel((x, 360)) for x in range(400, 880)}
    assert len(colors) == 1


def text_box(font_size, preset):
    frame = render([Text("Height", font_size=font_size)], preset).convert("RGB")
    plain = render([], preset).convert("RGB")
    left, top, right, bottom = ImageChops.difference(frame, plain).getbbox()
    return right - left, bottom - top


def test_font_size_counts_and_scales_with_the_resolution():
    small, large = text_box(20, "720p"), text_box(40, "720p")
    assert large[0] > 1.7 * small[0]
    hd = text_box(20, "1440p")
    assert hd[0] == pytest.approx(2 * small[0], rel=0.1)


def test_arrow_without_length_has_no_tip():
    tip, left, right = Arrow(start=(1, 1), end=(1, 1)).get_tip_points()
    assert tuple(left) == tuple(right) == tuple(tip)
