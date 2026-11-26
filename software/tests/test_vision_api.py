import asyncio

import httpx
import pytest

from lantern.main import create_app
from lantern.vision import sim
from lantern.vision.projector import DisplayProjector, ProjectorUnavailable
from lantern.vision.service import VisionService


def sim_app(tmp_path, world):
    def factory(config, _projector, _gravity):
        return VisionService(config, sim.SimCamera(world), sim.SimProjector(world), sim.SimServo(world),
                             world.accel_g, procam=world.procam)
    return create_app(config_path=tmp_path / "lantern.yaml", static_path=tmp_path / "none", settle_ms=10,
                      vision_factory=factory)


async def wait_state(client, *states, timeout=30.0):
    t = 0.0
    while t < timeout:
        s = (await client.get("/api/state")).json()
        if s["state"] in states:
            return s
        await asyncio.sleep(0.05)
        t += 0.05
    raise AssertionError(f"state stayed {s['state']}")


@pytest.mark.asyncio
async def test_vision_settle_enrol_and_recognise(tmp_path, make_world):
    world = make_world(sim.wall(1.6, seed=1), sim.Pose(yaw=10, pitch=5))
    app = sim_app(tmp_path, world)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        await client.post("/api/simulate/movement", json={"moving": True})
        r = await client.post("/api/simulate/settle")
        assert r.status_code == 200 and r.json()["state"] == "SETTLING"
        s = await wait_state(client, "UNKNOWN_SURFACE")
        assert s["blanked"] and s["vision"]["pending_enrollment"]

        r = await client.post("/api/vision/surfaces", json={"name": "wall", "channel": "status"})
        assert r.status_code == 200, r.text
        s = r.json()
        assert s["state"] == "DISPLAYING" and s["pose"] == "wall" and s["channel"] == "status"
        assert s["warp"].startswith("matrix3d(") and not s["blanked"]

        await client.post("/api/simulate/movement", json={"moving": True})
        moving = (await client.get("/api/state")).json()
        assert moving["blanked"] and moving["warp"] is None and moving["overlay"] is None

        await client.post("/api/simulate/settle")
        s = await wait_state(client, "DISPLAYING")
        assert s["pose"] == "wall" and s["vision"]["last_decision"]["reused_calibration"]

        png = await client.get("/api/vision/patterns/gray-x-0-p.png")
        assert png.status_code == 200 and png.headers["content-type"] == "image/png"
        assert (await client.get("/api/vision/patterns/nope.png")).status_code == 404
        jpg = await client.get("/api/vision/camera.jpg")
        assert jpg.status_code == 200 and jpg.content[:2] == b"\xff\xd8"

        scan = (await client.post("/api/vision/scan")).json()
        assert scan["plane"]["kind"] == "wall" and scan["correspondences"] > 1000
        assert (await client.post("/api/vision/autofocus")).json()["evaluations"] > 3

        r = await client.delete("/api/vision/surfaces/wall")
        assert r.status_code == 200 and "vision" not in r.json()["surfaces"]["wall"]


@pytest.mark.asyncio
async def test_movement_during_scan_aborts_and_stays_black(tmp_path, make_world):
    world = make_world()
    app = sim_app(tmp_path, world)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        await client.post("/api/simulate/settle")
        await wait_state(client, "SCANNING")
        await client.post("/api/simulate/movement", json={"moving": True})
        await asyncio.sleep(1.0)
        s = (await client.get("/api/state")).json()
        assert s["state"] == "MOVING" and s["blanked"] and s["overlay"] is None


@pytest.mark.asyncio
async def test_vision_disabled_endpoints_409(tmp_path):
    app = create_app(config_path=tmp_path / "lantern.yaml", settle_ms=10)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.post("/api/simulate/settle")).status_code == 409
        assert (await client.get("/api/state")).json()["vision"]["enabled"] is False


@pytest.mark.asyncio
async def test_display_projector_waits_for_ack():
    published = []

    async def publish():
        published.append(proj.overlay)

    proj = DisplayProjector(publish, lambda: 1, timeout_s=0.5, settle_s=0)
    task = asyncio.create_task(proj.show("white"))
    await asyncio.sleep(0.01)
    assert published[-1]["pattern"] == "white" and not task.done()
    proj.ack(published[-1]["id"])
    await task

    with pytest.raises(ProjectorUnavailable):
        await proj.show("black")  # never acknowledged
    none = DisplayProjector(publish, lambda: 0)
    with pytest.raises(ProjectorUnavailable):
        await none.show("white")
