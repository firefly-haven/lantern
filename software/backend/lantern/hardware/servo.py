"""Focus servo drivers (SG90 on a hardware PWM channel)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any


class ServoUnavailable(RuntimeError):
    pass


class Servo:
    """Base/null servo: autofocus is skipped when ``available`` is False."""

    available = False

    def __init__(self, min_deg: float = -55.0, max_deg: float = 55.0):
        self.min_deg, self.max_deg = min_deg, max_deg
        self.angle: float | None = None

    async def move(self, angle: float) -> None:
        raise ServoUnavailable("no focus servo configured")

    async def release(self) -> None:
        return None

    def snapshot(self) -> dict[str, Any]:
        return {"available": self.available, "angle_deg": self.angle, "driver": type(self).__name__,
                "range_deg": [self.min_deg, self.max_deg]}


class SysfsPwmServo(Servo):
    """Kernel PWM (``dtoverlay=pwm,pin=18,func=2`` -> pwmchip0/pwm0 on a Pi 4).

    SG90: 50 Hz, 1500 us centre, ~11.1 us/deg; ~0.1 s per 60 deg at 4.8 V."""

    available = True

    def __init__(self, chip: int = 0, channel: int = 0, center_us: float = 1500.0, us_per_deg: float = 1000 / 90,
                 min_deg: float = -55.0, max_deg: float = 55.0, invert: bool = False,
                 sec_per_deg: float = 0.1 / 60, settle_s: float = 0.08):
        super().__init__(min_deg, max_deg)
        self.root = Path(f"/sys/class/pwm/pwmchip{chip}")
        self.pwm = self.root / f"pwm{channel}"
        self.channel = channel
        self.center_us, self.us_per_deg, self.invert = center_us, us_per_deg, invert
        self.sec_per_deg, self.settle_s = sec_per_deg, settle_s
        if not self.root.exists():
            raise ServoUnavailable(f"{self.root} missing (enable dtoverlay=pwm)")
        if not self.pwm.exists():
            (self.root / "export").write_text(str(channel))
        self._write("period", 20_000_000)

    def _write(self, name: str, value: int) -> None:
        (self.pwm / name).write_text(str(int(value)))

    async def move(self, angle: float) -> None:
        angle = max(self.min_deg, min(self.max_deg, float(angle)))
        sign = -1 if self.invert else 1
        pulse_ns = (self.center_us + sign * angle * self.us_per_deg) * 1000
        travel = abs(angle - self.angle) if self.angle is not None else (self.max_deg - self.min_deg)
        await asyncio.to_thread(self._write, "duty_cycle", pulse_ns)
        await asyncio.to_thread(self._write, "enable", 1)
        self.angle = angle
        await asyncio.sleep(travel * self.sec_per_deg + self.settle_s)

    async def release(self) -> None:
        """Stop driving the servo so it doesn't buzz/heat while holding focus (the tab holds by friction)."""
        await asyncio.to_thread(self._write, "enable", 0)


def open_servo(cfg: dict[str, Any] | None) -> Servo:
    cfg = cfg or {}
    driver = cfg.get("driver", "none")
    lim = dict(min_deg=float(cfg.get("min_deg", -55)), max_deg=float(cfg.get("max_deg", 55)))
    if driver == "sysfs":
        try:
            return SysfsPwmServo(int(cfg.get("chip", 0)), int(cfg.get("channel", 0)),
                                 float(cfg.get("center_us", 1500)), float(cfg.get("us_per_deg", 1000 / 90)),
                                 invert=bool(cfg.get("invert", False)), **lim)
        except (ServoUnavailable, OSError):
            return Servo(**lim)
    return Servo(**lim)
