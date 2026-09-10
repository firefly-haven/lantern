from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any, Awaitable, Callable

from .config import ConfigStore

Publisher = Callable[[dict[str, Any]], Awaitable[None]]
TelemetryProvider = Callable[[], dict[str, Any]]


class LanternRuntime:
    def __init__(
        self,
        config: ConfigStore,
        settle_ms: int | None = None,
        imu_snapshot: TelemetryProvider | None = None,
    ):
        self.config = config
        self.settle_ms = settle_ms if settle_ms is not None else int(config.data["motion"]["settle_ms"])
        self.state = "IDLE"
        self.moving = False
        self.blanked = True
        self.pose: str | None = None
        self.channel: str | None = None
        self.confidence = 0.0
        self._generation = 0
        self._publish: Publisher | None = None
        self._imu_snapshot = imu_snapshot

    def set_publisher(self, publisher: Publisher) -> None:
        self._publish = publisher

    def snapshot(self) -> dict[str, Any]:
        snapshot = {
            "type": "state",
            "state": self.state,
            "moving": self.moving,
            "blanked": self.blanked,
            "pose": self.pose,
            "channel": self.channel,
            "confidence": self.confidence,
            "surfaces": self.config.data["surfaces"],
            "display": self.config.data["display"],
            "timestamp": datetime.now().astimezone().isoformat(),
        }
        if self._imu_snapshot:
            snapshot["imu"] = self._imu_snapshot()
        return snapshot

    async def _emit(self) -> None:
        if self._publish:
            await self._publish(self.snapshot())

    async def set_moving(self, moving: bool) -> dict[str, Any]:
        self._generation += 1
        self.moving = moving
        if moving:
            self.state = "MOVING"
            self.blanked = True
            self.pose = None
            self.channel = None
            self.confidence = 0.0
        else:
            self.state = "SETTLING"
            self.blanked = True
        await self._emit()
        return self.snapshot()

    async def settle_at(self, pose: str) -> dict[str, Any]:
        self._generation += 1
        generation = self._generation
        self.moving = False
        self.state = "SETTLING"
        self.blanked = True
        self.pose = None
        self.channel = None
        self.confidence = 0.0
        await self._emit()
        asyncio.create_task(self._finish_settling(pose, generation))
        return self.snapshot()

    async def _finish_settling(self, pose: str, generation: int) -> None:
        await asyncio.sleep(self.settle_ms / 1000)
        if generation != self._generation:
            return
        surface = self.config.data["surfaces"].get(pose)
        if surface is None:
            self.state = "IDLE"
            self.pose = None
            self.channel = None
            self.confidence = 0.0
            self.blanked = True
        else:
            self.state = "DISPLAYING"
            self.pose = pose
            self.channel = surface["channel"]
            self.confidence = 0.97
            self.blanked = False
        await self._emit()

    async def assign_channel(self, surface: str, channel: str) -> dict[str, Any]:
        self.config.set_channel(surface, channel)
        if self.pose == surface:
            self.channel = channel
        await self._emit()
        return self.snapshot()
