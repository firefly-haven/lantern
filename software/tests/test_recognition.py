import asyncio

import numpy as np

from lantern.vision import sim
from lantern.vision.recognition import Features, Recogniser, SurfaceSignature


async def ambient(world):
    await sim.SimProjector(world).show("black")
    return await sim.SimCamera(world).capture()


def sig(world, name, with_plane=True):
    f = Features.extract(asyncio.run(ambient(world)))
    g = np.array(list(world.accel_g().values()))
    p0, n = world.plane_proj()
    return SurfaceSignature(name, f, g, n if with_plane else None, world.axis_distance() if with_plane else None, f)


def view(world):
    return Features.extract(asyncio.run(ambient(world))), np.array(list(world.accel_g().values()))


def test_identifies_textured_surfaces_under_new_light_and_pose(make_world):
    rec = Recogniser()
    w_wall = make_world(sim.wall(1.6, kind="poster", seed=1), sim.Pose(yaw=5, pitch=4), ambient=0.3)
    w_desk = make_world(sim.desk(0.9, kind="wood", seed=3), sim.Pose(pitch=-65), ambient=0.3)
    w_shelf = make_world(sim.wall(1.2, kind="poster", seed=7), sim.Pose(yaw=-40, pitch=2), ambient=0.3)
    lib = [sig(w_wall, "wall"), sig(w_desk, "desk"), sig(w_shelf, "shelf")]
    # same places later: dimmer room, head re-aimed by a few degrees
    for world, name in ((w_wall, "wall"), (w_desk, "desk"), (w_shelf, "shelf")):
        world.ambient = 0.15
        world.pose = sim.Pose(world.pose.yaw + 3, world.pose.pitch - 2, world.pose.roll + 1)
        world._cache_key = None
        v, g = view(world)
        m = rec.identify(lib, v, g)
        assert m.name == name, (name, m.scores)
        assert m.method == "features" and m.confidence > 0.6
        assert m.view_shift_px is not None and m.view_shift_px > 5  # it moved: re-scan needed


def test_unknown_textured_surface_is_rejected(make_world):
    rec = Recogniser()
    lib = [sig(make_world(sim.wall(1.6, seed=1)), "wall")]
    v, g = view(make_world(sim.wall(1.6, seed=99)))
    assert rec.identify(lib, v, g).name is None


def test_gravity_gate_separates_identical_texture_at_different_orientations(make_world):
    rec = Recogniser()
    same = sim.texture("poster", 5)
    w1 = make_world(sim.Surface("wall", np.array([0, 1.5, 0.0]), np.array([0, -1.0, 0]), same), sim.Pose(pitch=5))
    lib = [sig(w1, "wall")]
    w2 = make_world(sim.Surface("ceiling", np.array([0, 0, 1.5]), np.array([0, 0, -1.0]), same), sim.Pose(pitch=85))
    v, g = view(w2)
    m = rec.identify(lib, v, g)
    assert m.name is None and m.scores["wall"]["gravity_deg"] > 25


def test_plain_wall_falls_back_to_gravity_plus_geometry(make_world):
    rec = Recogniser()
    plain = make_world(sim.wall(2.0, kind="plain", seed=4), sim.Pose(yaw=20, pitch=10))
    ceiling = make_world(sim.ceiling(1.4, kind="plain", seed=5), sim.Pose(pitch=80))
    lib = [sig(plain, "bedroom-wall"), sig(ceiling, "ceiling")]
    v, g = view(plain)
    p0, n = plain.plane_proj()
    m = rec.identify(lib, v, g)
    assert m.name is None  # no features to go on...
    m = rec.identify(lib, v, g, n, plain.axis_distance())
    assert m.name == "bedroom-wall" and m.method == "geometry"
    # ...but a plain wall at a very different distance is not claimed
    assert rec.identify(lib, v, g, n, plain.axis_distance() * 1.5).name is None


def test_signature_roundtrip(make_world):
    s = sig(make_world(), "wall")
    back = SurfaceSignature.load("wall", s.save())
    assert back.features.desc.shape == s.features.desc.shape
    assert np.allclose(back.gravity, s.gravity) and abs(back.distance_m - s.distance_m) < 1e-9
