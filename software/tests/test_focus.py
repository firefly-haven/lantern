import asyncio

import cv2
import numpy as np

from lantern.vision import sim
from lantern.vision.focus import FocusLUT, sharpness
from lantern.vision.structured_light import focus_pattern


def test_sharpness_drops_with_blur_and_ignores_brightness():
    img = focus_pattern(320, 200).astype(np.float32) / 255
    s = [sharpness(cv2.GaussianBlur(img, (0, 0), sg) if sg else img) for sg in (0, 0.8, 1.5, 3)]
    assert s == sorted(s, reverse=True)
    assert abs(sharpness(img * 0.5 + 0.1) / sharpness(img * 0.25 + 0.05) - 1) < 0.05


def test_lut_is_linear_in_inverse_distance():
    lut = FocusLUT()
    assert lut.predict(1.5) is None
    for d in (1.0, 2.5):
        lut.add(d, sim.focus_optimum(d))
    assert abs(lut.predict(1.5) - sim.focus_optimum(1.5)) < 0.01
    lut.add(1.02, 0.0)  # replaces the nearby 1.0 m entry
    assert len(lut.entries) == 2


def test_autofocus_full_sweep_then_seeded(make_world, make_service):
    world = make_world(sim.wall(1.6), sim.Pose(pitch=4))
    svc = make_service(world)
    first = asyncio.run(svc.focus(1.6))
    opt = sim.focus_optimum(world.axis_distance())
    assert abs(first.angle_deg - opt) < 1.0
    # second surface: the LUT now has one point, so the search is seeded and short
    world.surface = sim.wall(1.25, seed=3)
    world._cache_key = None
    second = asyncio.run(svc.focus(world.axis_distance()))
    assert abs(second.angle_deg - sim.focus_optimum(world.axis_distance())) < 1.0
    assert svc.lut.to_list() and len(svc.lut.entries) == 2


def test_autofocus_with_backlash_still_lands_on_focus(make_world, make_service):
    world = make_world(sim.wall(2.0), sim.Pose())
    svc = make_service(world)
    svc.servo = sim.SimServo(world, backlash_deg=2.0)
    res = asyncio.run(svc.focus(2.0))
    assert abs(world.servo_deg - sim.focus_optimum(world.axis_distance())) < 1.2
    assert res.evaluations < 40


def test_no_servo_means_no_autofocus(make_world, make_service):
    world = make_world()
    svc = make_service(world, servo=False)
    assert asyncio.run(svc.focus(1.5)) is None
