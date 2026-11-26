"""CPU budget of the vision stages at full resolution (run pinned to one core, e.g. `taskset -c 0`)."""
import asyncio, time
import numpy as np
from lantern.vision import sim
from lantern.vision.focus import sharpness
from lantern.vision.geometry import fit_plane, solve_keystone, triangulate
from lantern.vision.recognition import Features, Recogniser, SurfaceSignature
from lantern.vision.structured_light import decode, pattern_sequence


async def main():
    rig = sim.default_rig((1280, 720))
    world = sim.SimWorld(rig, sim.wall(1.6), sim.Pose(yaw=10, pitch=5))
    cam, proj = sim.SimCamera(world), sim.SimProjector(world)
    frames = {}
    for s in pattern_sequence(1280, 800):
        await proj.show(s.name)
        frames[s.name] = await cam.capture()
    await proj.show("black")
    amb = await cam.capture()
    t = {}
    a = time.perf_counter(); corr = decode(frames, 1280, 800); t["decode 28 frames"] = time.perf_counter() - a
    a = time.perf_counter(); X = triangulate(rig, corr.cam, corr.proj); pl, inl = fit_plane(X)
    ks = solve_keystone(rig, pl, X[inl], rig.up_vector(world.accel_g())); t["triangulate+plane+keystone"] = time.perf_counter() - a
    a = time.perf_counter(); f = Features.extract(amb); t["ORB extract"] = time.perf_counter() - a
    lib = [SurfaceSignature(f"s{i}", Features.extract((np.roll(amb, 37 * i, axis=1))), None) for i in range(8)]
    a = time.perf_counter(); Recogniser().identify(lib, f, None); t["match vs 8 surfaces"] = time.perf_counter() - a
    a = time.perf_counter(); [sharpness(amb) for _ in range(10)]; t["sharpness x1 frame"] = (time.perf_counter() - a) / 10
    for k, v in t.items():
        print(f"{k:32s} {v * 1000:7.1f} ms")
    print("correspondences", len(corr.cam))

asyncio.run(main())
