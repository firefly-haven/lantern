import asyncio

import pytest

from lantern.vision import sim
from lantern.vision.service import VisionAborted


def gray_frames(proj):
    return [n for n in proj.shown if n.startswith("gray-")]


def test_unknown_then_enrol_then_recognised_with_reused_calibration(make_world, make_service):
    world = make_world(sim.wall(1.6, seed=1), sim.Pose(yaw=8, pitch=5))
    svc = make_service(world)
    d = asyncio.run(svc.on_settled())
    assert d.surface is None and d.method == "none" and svc.status()["pending_enrollment"]

    e = asyncio.run(svc.enroll("living-room", "status"))
    assert e.surface == "living-room" and e.keystone["css"].startswith("matrix3d(")
    assert e.focus_deg is not None
    surf = svc.config.data["surfaces"]["living-room"]
    assert surf["channel"] == "status" and surf["vision"]["distance_m"] > 1.5
    assert (svc.store / "living-room.npz").exists()

    # settle again without moving: recognised from features, stored calibration reused, no flashing
    svc.projector.shown.clear()
    d2 = asyncio.run(svc.on_settled())
    assert d2.surface == "living-room" and d2.reused_calibration
    assert gray_frames(svc.projector) == []
    assert svc.projector.overlay is None


def test_moved_head_rescans_and_refocuses(make_world, make_service):
    world = make_world(sim.wall(1.6, seed=1), sim.Pose(yaw=8, pitch=5))
    svc = make_service(world)
    asyncio.run(svc.enroll("wall", "clock"))
    world.pose = sim.Pose(yaw=14, pitch=7)  # re-aimed
    world._cache_key = None
    svc.projector.shown.clear()
    d = asyncio.run(svc.on_settled())
    assert d.surface == "wall" and not d.reused_calibration
    assert len(gray_frames(svc.projector)) == 26
    assert d.scan["plane"]["kind"] == "wall"


def test_library_persists_across_restart(make_world, make_service):
    world = make_world(sim.desk(0.9, seed=3), sim.Pose(pitch=-60))
    svc = make_service(world)
    asyncio.run(svc.enroll("desk", "clock"))
    svc2 = make_service(world)  # same config + store paths
    assert "desk" in svc2.library
    assert asyncio.run(svc2.on_settled()).surface == "desk"


def test_abort_mid_scan(make_world, make_service):
    world = make_world()
    svc = make_service(world)
    calls = {"n": 0}

    def abort():
        calls["n"] += 1
        return calls["n"] > 10

    with pytest.raises(VisionAborted):
        asyncio.run(svc.on_settled(abort=abort))
    assert svc.projector.overlay is None and svc.busy is None


def test_forget(make_world, make_service):
    world = make_world()
    svc = make_service(world)
    asyncio.run(svc.enroll("poster", "clock"))
    assert svc.forget("poster")
    assert "poster" not in svc.library and "poster" not in svc.config.data["surfaces"]
    assert not svc.forget("poster")


def test_bad_names_rejected(make_world, make_service):
    svc = make_service(make_world())
    with pytest.raises(ValueError):
        asyncio.run(svc.enroll("../etc", "clock"))
