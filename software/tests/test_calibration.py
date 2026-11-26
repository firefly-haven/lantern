import asyncio

import numpy as np

from lantern.vision import sim
from lantern.vision.calibration import snap_normal


def test_snap_normal_to_room_axes():
    up = np.array([0.0, -1.0, 0.0])
    n, k = snap_normal(np.array([0.05, -0.99, 0.1]) / np.linalg.norm([0.05, -0.99, 0.1]), up, 20)
    assert k == "floor" and np.allclose(n, up)
    n, k = snap_normal(np.array([0.0, 0.98, -0.2]) / np.linalg.norm([0, 0.98, -0.2]), up, 20)
    assert k == "ceiling" and np.allclose(n, -up)
    n, k = snap_normal(np.array([0.3, -0.1, -0.95]) / np.linalg.norm([0.3, -0.1, -0.95]), up, 20)
    assert k == "wall" and abs(n @ up) < 1e-9
    n, k = snap_normal(np.array([0.0, -0.7, -0.7]) / np.sqrt(0.98), up, 20)
    assert k == "free"


def test_self_calibration_fixes_a_miscalibrated_rig(make_world, make_service, truth_rig):
    believed = sim.perturbed(truth_rig, (1.5, -1, 1), (0.4, -0.3, 0.25), 0.01)
    believed.projector.fx *= 1.008
    believed.projector.fy *= 1.008
    world = make_world(sim.ceiling(1.5), sim.Pose(pitch=80))
    svc = make_service(world, procam=believed, calibration={"auto": False, "min_observations": 5,
                                                            "max_observations": 40, "last": None})

    def wall_error():
        world.surface, world.pose = sim.wall(1.7, seed=11), sim.Pose(yaw=18, pitch=6, roll=2)
        world._cache_key = None
        keep = list(svc.observations)
        res = asyncio.run(svc.scan())
        svc.observations = keep
        _, n = world.plane_proj()
        return float(np.degrees(np.arccos(min(1.0, abs(res.plane.normal @ n)))))

    before = wall_error()
    assert before > 3  # the 41 mm baseline makes small rig errors large
    for surf, pose in [(sim.ceiling(1.5, seed=21), sim.Pose(pitch=85)),
                       (sim.ceiling(1.5, seed=22), sim.Pose(pitch=65, yaw=20, roll=8)),
                       (sim.desk(0.9, seed=23), sim.Pose(pitch=-70, roll=-6)),
                       (sim.desk(0.8, seed=24), sim.Pose(pitch=-55, yaw=-15, roll=10)),
                       (sim.wall(1.6, seed=25), sim.Pose(yaw=10, pitch=8)),
                       (sim.wall(1.4, seed=26), sim.Pose(yaw=-20, pitch=-4, roll=5))]:
        world.surface, world.pose = surf, pose
        world._cache_key = None
        asyncio.run(svc.scan())
    info = svc.calibrate()
    assert info["applied"]
    assert info["rms_normal_error_deg_after"] < 0.5
    assert wall_error() < 1.0
    # persisted: a new service built from the saved config gets the calibrated rig
    assert svc.config.data["vision"]["camera"]["intrinsics"]["fx"] != believed.camera.fx
