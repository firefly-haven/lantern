from __future__ import annotations

import asyncio
import math
import time
from datetime import datetime
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from .config import ConfigStore

if TYPE_CHECKING:
    from .vision.service import Decision, VisionService

Publisher = Callable[[dict[str, Any]], Awaitable[None]]
TelemetryProvider = Callable[[], dict[str, Any]]


class LanternRuntime:
    def __init__(
        self,
        config: ConfigStore,
        settle_ms: int | None = None,
        imu_snapshot: TelemetryProvider | None = None,
        vision: "VisionService | None" = None,
    ):
        self.config = config
        self.settle_ms = settle_ms if settle_ms is not None else int(config.data["motion"]["settle_ms"])
        self.state = "IDLE"
        self.moving = False
        self.blanked = True
        self.pose: str | None = None
        self.channel: str | None = None
        self.confidence = 0.0
        self.warp: str | None = None
        self.error: str | None = None
        self._generation = 0
        self._publish: Publisher | None = None
        self._imu_snapshot = imu_snapshot
        self.vision = vision
        self._still_since: float | None = None
        self._tasks: set[asyncio.Task] = set()

    def set_publisher(self, publisher: Publisher) -> None:
        self._publish = publisher

    def snapshot(self) -> dict[str, Any]:
        overlay = getattr(self.vision.projector, "overlay", None) if self.vision else None
        snapshot = {
            "type": "state",
            "state": self.state,
            "moving": self.moving,
            "blanked": self.blanked,
            "pose": self.pose,
            "channel": self.channel,
            "confidence": self.confidence,
            "warp": self.warp,
            "overlay": overlay,
            "error": self.error,
            "surfaces": self.config.data["surfaces"],
            "display": self.config.data["display"],
            "motion_auto": bool(self.config.data["motion"].get("auto", False)),
            "vision": self.vision.status() if self.vision else {"enabled": False, "ready": False},
            "timestamp": datetime.now().astimezone().isoformat(),
        }
        if self._imu_snapshot:
            snapshot["imu"] = self._imu_snapshot()
        return snapshot

    async def emit(self) -> None:
        if self._publish:
            await self._publish(self.snapshot())

    async def _emit(self) -> None:
        await self.emit()

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def _blank(self) -> None:
        self.blanked = True
        self.pose = None
        self.channel = None
        self.confidence = 0.0
        self.warp = None

    async def set_moving(self, moving: bool) -> dict[str, Any]:
        self._generation += 1
        self.moving = moving
        if moving:
            self.state = "MOVING"
            self._blank()
            if self.vision is not None and hasattr(self.vision.projector, "overlay"):
                self.vision.projector.overlay = None  # never leave a pattern up while moving
        else:
            self.state = "SETTLING"
            self.blanked = True
        await self._emit()
        return self.snapshot()

    def _begin_settling(self) -> int:
        self._generation += 1
        self.moving = False
        self.state = "SETTLING"
        self.error = None
        self._blank()
        return self._generation

    async def settle_at(self, pose: str) -> dict[str, Any]:
        """Simulated pose (V0.1 path): no camera involved."""
        generation = self._begin_settling()
        await self._emit()
        self._spawn(self._finish_settling(pose, generation))
        return self.snapshot()

    async def _finish_settling(self, pose: str, generation: int) -> None:
        await asyncio.sleep(self.settle_ms / 1000)
        if generation != self._generation:
            return
        surface = self.config.data["surfaces"].get(pose)
        if surface is None:
            self.state = "IDLE"
            self._blank()
        else:
            self.state = "DISPLAYING"
            self.pose = pose
            self.channel = surface["channel"]
            self.confidence = 0.97
            self.blanked = False
            self.warp = ((surface.get("vision") or {}).get("keystone") or {}).get("css")
        await self._emit()

    # ------------------------------------------------------------------ vision
    async def settle_vision(self) -> dict[str, Any]:
        if self.vision is None:
            raise RuntimeError("vision is not configured")
        generation = self._begin_settling()
        await self._emit()
        self._spawn(self._finish_vision(generation))
        return self.snapshot()

    async def _finish_vision(self, generation: int) -> None:
        from .vision.service import VisionAborted

        assert self.vision is not None
        await asyncio.sleep(self.settle_ms / 1000)
        if generation != self._generation:
            return
        self.state = "SCANNING"
        await self._emit()
        try:
            decision = await self.vision.on_settled(abort=lambda: generation != self._generation)
        except VisionAborted:
            return
        except Exception as exc:  # fail safe: stay black
            if generation != self._generation:
                return
            self.state = "VISION_ERROR"
            self.error = f"{type(exc).__name__}: {exc}"
            self._blank()
            await self._emit()
            return
        if generation != self._generation:
            return
        self._apply(decision)
        await self._emit()

    def _apply(self, decision: "Decision") -> None:
        threshold = float(self.config.data["vision"].get("min_confidence", 0.45)) if "vision" in self.config.data else 0.45
        if decision.surface and (decision.confidence >= threshold or decision.method in ("geometry", "enrolled")):
            surface = self.config.data["surfaces"].get(decision.surface, {})
            self.state = "DISPLAYING"
            self.pose = decision.surface
            self.channel = surface.get("channel", "clock")
            self.confidence = decision.confidence
            self.warp = (decision.keystone or {}).get("css")
            self.blanked = False
        else:
            self.state = "UNKNOWN_SURFACE"
            self._blank()

    async def enroll(self, name: str, channel: str) -> dict[str, Any]:
        if self.vision is None:
            raise RuntimeError("vision is not configured")
        self._generation += 1
        generation = self._generation
        self.state = "ENROLLING"
        self.error = None
        self._blank()
        await self._emit()
        try:
            decision = await self.vision.enroll(name, channel, abort=lambda: generation != self._generation)
        except Exception as exc:
            if generation == self._generation:
                self.state = "VISION_ERROR"
                self.error = f"{type(exc).__name__}: {exc}"
                await self._emit()
            raise
        if generation == self._generation:
            self._apply(decision)
            await self._emit()
        return self.snapshot()

    async def assign_channel(self, surface: str, channel: str) -> dict[str, Any]:
        self.config.set_channel(surface, channel)
        if self.pose == surface:
            self.channel = channel
        await self._emit()
        return self.snapshot()

    # ------------------------------------------------------------------ IMU-driven motion
    async def imu_tick(self, imu: dict[str, Any], now: float | None = None) -> None:
        """Gyro-threshold motion detection; active only when ``motion.auto`` is true."""
        motion = self.config.data["motion"]
        if not motion.get("auto", False):
            return
        now = time.monotonic() if now is None else now
        gyro = imu.get("gyro_dps") if imu.get("connected") else None
        if gyro is None:  # sensor failure: fail safe to black
            self._still_since = None
            if not self.moving:
                await self.set_moving(True)
            return
        rate = math.sqrt(sum(float(v) ** 2 for v in gyro.values()))
        if rate > float(motion.get("gyro_threshold_dps", 20.0)):
            self._still_since = None
            if not self.moving:
                await self.set_moving(True)
            return
        if not self.moving:
            return
        if self._still_since is None:
            self._still_since = now
        elif (now - self._still_since) * 1000 >= float(motion.get("still_ms", 300)):
            self._still_since = None
            if self.vision is not None and self.vision.ready:
                await self.settle_vision()
            else:
                await self.set_moving(False)
