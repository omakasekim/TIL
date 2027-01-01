"""The numbers behind the scenes, checked against known results."""

import math

import numpy as np
import pytest

from math_video_engine.scenes.calculus import secant
from math_video_engine.scenes.fourier import FourierEpicyclesScene
from math_video_engine.scenes.goldbach import ternary_goldbach_triplets
from math_video_engine.scenes.neural_networks import GradientDescentOptimizationScene as Descent
from math_video_engine.scenes.physics_pi import PiCollidingBlocksScene, colliding_blocks
from math_video_engine.scenes.veritasium import double_slit_intensity, logistic_attractor, period_two_cycle


@pytest.mark.parametrize("digits", [0, 1, 2, 3])
def test_colliding_blocks_count_the_digits_of_pi(digits):
    states = colliding_blocks(100.0 ** digits, small_gap=2.0, big_gap=5.0, speed=1.0)
    assert len(states) - 1 == math.floor(math.pi * 10 ** digits)


def test_colliding_blocks_obey_the_conservation_laws():
    states = colliding_blocks(16.0, small_gap=2.0, big_gap=5.0, speed=1.0)
    assert len(states) - 1 == 12
    for s in states:
        assert s.small_velocity ** 2 + 16.0 * s.big_velocity ** 2 == pytest.approx(16.0)
        assert -1e-9 <= s.small_gap <= s.big_gap + 1e-9
    assert [s.time for s in states] == sorted(s.time for s in states)


def test_pi_scene_ends_with_the_right_count():
    assert len(colliding_blocks(PiCollidingBlocksScene.MASS_RATIO, 2.6, 5.9, 2.0)) - 1 == 31


@pytest.mark.parametrize("r", [3.0, 3.2, 3.4, 1.0 + math.sqrt(6.0)])
def test_period_two_cycle(r):
    high, low = period_two_cycle(r)
    assert r * high * (1 - high) == pytest.approx(low)
    assert r * low * (1 - low) == pytest.approx(high)


def test_period_two_branches_start_at_the_fixed_point():
    assert period_two_cycle(3.0) == pytest.approx((2.0 / 3.0, 2.0 / 3.0))


def test_logistic_attractor_doubles_its_period():
    def period(r):
        return len({round(x, 6) for x in logistic_attractor(r, samples=64)})

    assert [period(r) for r in (2.8, 3.3, 3.5, 3.55)] == [1, 2, 4, 8]
    assert period(3.9) == 64


def test_double_slit_maxima_and_minima():
    args = dict(slit_distance=1.0, slit_width=0.4, wavelength=0.1)
    assert double_slit_intensity(0.0, **args) == 1.0
    assert double_slit_intensity(0.05, **args) == pytest.approx(0.0, abs=1e-12)
    assert double_slit_intensity(0.1, **args) == pytest.approx((math.sin(0.4 * math.pi) / (0.4 * math.pi)) ** 2)


def test_epicycle_curve_is_closed():
    np.testing.assert_allclose(FourierEpicyclesScene.joints(0.0), FourierEpicyclesScene.joints(2.0 * math.pi), atol=1e-12)


def test_descent_follows_the_gradient():
    h = 1e-6
    x, y = Descent.START
    numeric = (
        (Descent.loss(x + h, y) - Descent.loss(x - h, y)) / (2 * h),
        (Descent.loss(x, y + h) - Descent.loss(x, y - h)) / (2 * h),
    )
    assert Descent.gradient(x, y) == pytest.approx(numeric, rel=1e-6)
    path = Descent.descend()
    losses = [Descent.loss(*p) for p in path]
    assert losses == sorted(losses, reverse=True)
    assert path[-1] == pytest.approx(Descent.MINIMUM, abs=0.02)


def test_secant_passes_through_both_points():
    def f(x):
        return 0.35 * x * x

    line = secant(f, 1.5, 1.5, length=6.5)
    along = line.get_unit_vector()
    for x in (1.5, 3.0):
        offset = np.array([x, f(x)]) - line.start
        assert abs(along[0] * offset[1] - along[1] * offset[0]) < 1e-12
        assert 0.0 <= offset @ along <= line.get_length()


def test_hundred_prisoners_probability():
    assert 1.0 - sum(1.0 / k for k in range(51, 101)) == pytest.approx(0.3118, abs=5e-5)


def test_all_ternary_triplets_of_27():
    assert ternary_goldbach_triplets(27, limit=100) == [
        (2, 2, 23), (3, 5, 19), (3, 7, 17), (3, 11, 13), (5, 5, 17), (5, 11, 11), (7, 7, 13)
    ]
