"""MPU-6050 I²C adapter and live telemetry monitor."""

from __future__ import annotations

import asyncio
import struct
from datetime import datetime
from typing import Any


class ImuUnavailable(RuntimeError):
    pass


def decode_mpu6050_sample(raw: bytes) -> dict[str, dict[str, float]]:
    if len(raw) != 14:
        raise ValueError("MPU-6050 sample must contain 14 bytes")
    ax, ay, az, _temperature, gx, gy, gz = struct.unpack(">7h", raw)
    return {
        "accel_g": {"x": ax / 16384, "y": ay / 16384, "z": az / 16384},
        "gyro_dps": {"x": gx / 131, "y": gy / 131, "z": gz / 131},
    }


class Mpu6050:
    def __init__(self, bus_number: int = 1, address: int = 0x68):
        try:
            from smbus2 import SMBus, i2c_msg
        except ImportError as exc:
            raise ImuUnavailable("smbus2 is not installed") from exc
        self.address = address
        self._i2c_msg = i2c_msg
        self._bus = SMBus(bus_number)
        try:
            identity = self._bus.read_byte_data(address, 0x75)
            if identity != 0x68:
                raise ImuUnavailable(f"unexpected WHO_AM_I value 0x{identity:02x}")
            self._bus.write_byte_data(address, 0x6B, 0)
        except Exception:
            self._bus.close()
            raise

    def read(self) -> dict[str, dict[str, float]]:
        write = self._i2c_msg.write(self.address, [0x3B])
        read = self._i2c_msg.read(self.address, 14)
        self._bus.i2c_rdwr(write, read)
        return decode_mpu6050_sample(bytes(read))

    def close(self) -> None:
        self._bus.close()


class ImuMonitor:
    def __init__(self, interval_seconds: float = 0.1):
        self.interval_seconds = interval_seconds
        self._device: Mpu6050 | None = None
        self._task: asyncio.Task[None] | None = None
        self._status: dict[str, Any] = {
            "connected": False,
            "model": "MPU-6050",
            "bus": 1,
            "address": "0x68",
            "accel_g": None,
            "gyro_dps": None,
            "sampled_at": None,
            "error": None,
        }

    def snapshot(self) -> dict[str, Any]:
        return dict(self._status)

    async def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        if self._device:
            self._device.close()
            self._device = None

    async def _run(self) -> None:
        while True:
            try:
                if self._device is None:
                    self._device = Mpu6050()
                sample = self._device.read()
                self._status.update(
                    connected=True,
                    accel_g=sample["accel_g"],
                    gyro_dps=sample["gyro_dps"],
                    sampled_at=datetime.now().astimezone().isoformat(),
                    error=None,
                )
            except Exception as exc:
                if self._device:
                    self._device.close()
                    self._device = None
                self._status.update(connected=False, error=str(exc))
            await asyncio.sleep(self.interval_seconds)
