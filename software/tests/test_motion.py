import asyncio

from lantern.config import ConfigStore
from lantern.runtime import LanternRuntime


def imu(gyro=(0, 0, 0), connected=True):
    return {"connected": connected, "gyro_dps": None if not connected else dict(zip("xyz", gyro)),
            "accel_g": {"x": 0, "y": 0, "z": 1}}


def test_gyro_drives_moving_and_settling(tmp_path):
    async def run():
        cfg = ConfigStore(tmp_path / "l.yaml")
        rt = LanternRuntime(cfg, settle_ms=10)
        await rt.imu_tick(imu((80, 0, 0)), now=0.0)
        assert rt.state == "IDLE"  # auto motion is opt-in
        cfg.data["motion"]["auto"] = True
        await rt.imu_tick(imu((80, 0, 0)), now=0.0)
        assert rt.state == "MOVING" and rt.blanked
        await rt.imu_tick(imu((2, 1, 0)), now=0.1)
        await rt.imu_tick(imu((2, 1, 0)), now=0.2)
        assert rt.state == "MOVING"  # not still for long enough yet
        await rt.imu_tick(imu((2, 1, 0)), now=0.45)
        assert rt.state == "SETTLING" and not rt.moving
        await rt.imu_tick(imu(connected=False), now=0.5)
        assert rt.state == "MOVING" and rt.blanked  # sensor failure fails safe
    asyncio.run(run())
