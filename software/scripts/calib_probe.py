"""Probe: does self-calibration recover a miscalibrated rig from ordinary scans?"""
import asyncio, copy, sys, time
import numpy as np
from lantern.config import ConfigStore
from lantern.vision import sim
from lantern.vision.service import VisionService


def wall_err(svc, world):
    res = svc.last_scan
    p0, n = world.plane_proj()
    return float(np.degrees(np.arccos(np.clip(abs(res.plane.normal @ n), -1, 1))))


async def main(tmp):
    truth = sim.default_rig()
    believed = sim.perturbed(truth, (1.5, -1, 1), (0.4, -0.3, 0.25), 0.01)
    believed.projector.fx *= 1.008
    believed.projector.fy *= 1.008
    cfg = ConfigStore(f"{tmp}/cal.yaml")
    world = sim.SimWorld(truth, sim.ceiling(1.5), sim.Pose(pitch=80), seed=2)
    svc = VisionService(cfg, sim.SimCamera(world), sim.SimProjector(world), sim.SimServo(world), world.accel_g,
                        store_dir=f"{tmp}/surfaces", procam=believed)
    svc.cfg["calibration"]["auto"] = False

    test = [(sim.wall(1.7, seed=11), sim.Pose(yaw=18, pitch=6, roll=2)),
            (sim.wall(1.3, seed=12), sim.Pose(yaw=-25, pitch=12)),
            (sim.ceiling(1.3, kind="poster", seed=13), sim.Pose(pitch=70, yaw=30, roll=-5))]

    async def evaluate(label):
        errs = []
        for surf, pose in test:
            world.surface, world.pose = surf, pose
            world._cache_key = None
            n_before = len(svc.observations)
            await svc.scan()
            # keep evaluation scans out of the calibration set
            svc.observations = svc.observations[:n_before]
            p0, n = world.plane_proj()
            raw = svc.last_scan
            errs.append(round(float(np.degrees(np.arccos(np.clip(abs(raw.plane.normal @ n), -1, 1)))), 2))
        print(label, "normal errors (deg, after gravity snap):", errs)

    await evaluate("BEFORE")
    cal_poses = [(sim.ceiling(1.5, seed=21), sim.Pose(pitch=85)), (sim.ceiling(1.5, seed=22), sim.Pose(pitch=65, yaw=20, roll=8)),
                 (sim.desk(0.9, seed=23), sim.Pose(pitch=-70, roll=-6)), (sim.desk(0.8, seed=24), sim.Pose(pitch=-55, yaw=-15, roll=10)),
                 (sim.wall(1.6, seed=25), sim.Pose(yaw=10, pitch=8)), (sim.wall(1.4, seed=26), sim.Pose(yaw=-20, pitch=-4, roll=5)),
                 (sim.ceiling(1.4, seed=27), sim.Pose(pitch=75, roll=-10, yaw=-40))]
    for surf, pose in cal_poses:
        world.surface, world.pose = surf, pose
        world._cache_key = None
        await svc.scan()
    t = time.perf_counter()
    info = svc.calibrate()
    print("calibrate", round(time.perf_counter() - t, 2), "s", {k: info[k] for k in ("observations", "kinds", "rms_normal_error_deg_before", "rms_normal_error_deg_after", "applied")})
    print("params", info["params"])
    await evaluate("AFTER ")

asyncio.run(main(sys.argv[1]))
