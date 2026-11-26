import asyncio

import numpy as np
import pytest

from conftest import rect_metrics, rect_on_true_plane
from lantern.vision import sim
from lantern.vision.geometry import Keystone, largest_rect


@pytest.mark.parametrize("surface,pose", [
    (sim.wall(1.6), sim.Pose(yaw=15, pitch=5, roll=3)),
    (sim.wall(1.2), sim.Pose(yaw=-30, pitch=-5)),
    (sim.ceiling(1.4), sim.Pose(pitch=80, yaw=10)),
    (sim.desk(0.9), sim.Pose(pitch=-60, roll=5)),
])
def test_scan_recovers_plane_and_an_upright_rectangle(make_world, make_service, surface, pose):
    world = make_world(surface, pose)
    svc = make_service(world)
    res = asyncio.run(svc.scan())
    p0, n = world.plane_proj()
    assert np.degrees(np.arccos(min(1.0, abs(res.plane.normal @ n)))) < 1.0
    assert abs(res.plane.axis_distance - world.axis_distance()) < 0.02 * world.axis_distance()

    q, X = rect_on_true_plane(world, res.keystone.homography)
    angles, aspect = rect_metrics(X)
    assert max(abs(a - 90) for a in angles) < 1.0
    assert abs(aspect - 1.6) < 0.016
    assert (q[:, 0] > -1).all() and (q[:, 0] < 1281).all() and (q[:, 1] > -1).all() and (q[:, 1] < 801).all()
    up = world.up_proj()
    up_on_plane = up - (up @ n) * n
    if np.linalg.norm(up_on_plane) > 0.35:  # walls: content 'up' follows gravity
        vertical = X[0] - X[3]
        cosang = vertical @ up_on_plane / np.linalg.norm(vertical) / np.linalg.norm(up_on_plane)
        assert np.degrees(np.arccos(min(1.0, cosang))) < 1.0
        assert res.keystone.up_source == "gravity"
        assert res.plane.kind == "wall"
    else:
        assert res.plane.kind in ("floor", "ceiling")


def test_rectangle_stays_on_a_wall_that_ends(make_world, make_service):
    # the wall stops 0.25 m right of centre: part of the projection spills past its edge
    surface = sim.wall(1.6, half_extent_m=(0.25, 2.0))
    surface.point_w = surface.point_w + np.array([-0.0, 0, 0])
    world = make_world(surface, sim.Pose(pitch=5))
    res = asyncio.run(make_service(world).scan())
    _, X = rect_on_true_plane(world, res.keystone.homography)
    p0, n = world.plane_proj()
    W = sim.Pose(pitch=5).world_to_projector()
    xw = (W.T @ X.T).T  # back to world: wall edge at x = +0.25
    assert xw[:, 0].max() < 0.25 + 0.01
    assert res.keystone.rect_size_m[0] < 0.25 + 0.5  # narrower than the full throw


def test_largest_rect_in_square():
    sq = np.array([[0, 0], [2, 0], [2, 2], [0, 2.0]])
    c, s = largest_rect(sq, 1.0)
    assert np.allclose(c, [1, 1], atol=0.02) and abs(s - 1.0) < 0.01
    c, s = largest_rect(sq, 2.0)
    assert abs(s - 0.5) < 0.01


def test_css_matrix3d_is_column_major_homography():
    H = np.array([[2.0, 0.1, 5], [0.2, 3.0, 7], [0.001, 0.002, 1]])
    ks = Keystone(H, (1, 1), np.zeros((4, 2)), "gravity", 1.0)
    vals = [float(v) for v in ks.css_matrix3d()[len("matrix3d("):-1].split(",")]
    assert vals[0] == 2.0 and vals[1] == 0.2 and vals[3] == 0.001
    assert vals[12] == 5 and vals[13] == 7 and vals[15] == 1
