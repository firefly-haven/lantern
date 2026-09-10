import asyncio

import httpx
import pytest

from lantern.main import create_app


@pytest.mark.asyncio
async def test_initial_state_is_blanked_until_a_pose_is_selected(tmp_path):
    app = create_app(config_path=tmp_path / "lantern.yaml", settle_ms=10)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/state")

    assert response.status_code == 200
    assert response.json()["state"] == "IDLE"
    assert response.json()["blanked"] is True
    assert response.json()["imu"]["model"] == "MPU-6050"
    assert response.json()["imu"]["connected"] is False


@pytest.mark.asyncio
async def test_simulated_motion_blanks_then_settled_pose_selects_channel(tmp_path):
    app = create_app(config_path=tmp_path / "lantern.yaml", settle_ms=10)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        moving = await client.post("/api/simulate/movement", json={"moving": True})
        settling = await client.post("/api/simulate/pose", json={"pose": "desk"})
        await asyncio.sleep(0.03)
        displayed = await client.get("/api/state")

    assert moving.json()["state"] == "MOVING"
    assert moving.json()["blanked"] is True
    assert settling.json()["state"] == "SETTLING"
    assert displayed.json()["state"] == "DISPLAYING"
    assert displayed.json()["pose"] == "desk"
    assert displayed.json()["channel"] == "clock"
    assert displayed.json()["blanked"] is False


@pytest.mark.asyncio
async def test_unknown_pose_remains_black(tmp_path):
    app = create_app(config_path=tmp_path / "lantern.yaml", settle_ms=10)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        await client.post("/api/simulate/movement", json={"moving": True})
        await client.post("/api/simulate/pose", json={"pose": "unknown"})
        await asyncio.sleep(0.03)
        state = (await client.get("/api/state")).json()

    assert state["state"] == "IDLE"
    assert state["pose"] is None
    assert state["channel"] is None
    assert state["blanked"] is True


@pytest.mark.asyncio
async def test_channel_assignment_is_persisted(tmp_path):
    config_path = tmp_path / "lantern.yaml"
    app = create_app(config_path=config_path, settle_ms=10)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.put("/api/surfaces/wall/channel", json={"channel": "status"})
    assert response.status_code == 200

    restarted = create_app(config_path=config_path, settle_ms=10)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=restarted), base_url="http://test") as client:
        state = (await client.get("/api/state")).json()

    assert state["surfaces"]["wall"]["channel"] == "status"
