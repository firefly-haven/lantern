"""Projector output for vision patterns.

The projector is driven by the kiosk browser, so patterns are shown by publishing an
``overlay`` in the state stream; the /display page loads the image, waits for it to be
painted and sends ``{"type": "pattern_ack", "id": ...}`` back over the WebSocket.
"""

from __future__ import annotations

import asyncio
import itertools
from typing import Any, Awaitable, Callable


class ProjectorUnavailable(RuntimeError):
    pass


class Projector:
    overlay: dict[str, Any] | None = None

    async def show(self, name: str | None) -> None:  # None clears the overlay
        raise NotImplementedError


class DisplayProjector(Projector):
    def __init__(self, publish: Callable[[], Awaitable[None]], displays: Callable[[], int],
                 timeout_s: float = 2.5, settle_s: float = 0.03):
        self._publish = publish
        self._displays = displays
        self._ids = itertools.count(1)
        self._waiting: dict[int, asyncio.Future] = {}
        self.overlay: dict[str, Any] | None = None
        self.timeout_s, self.settle_s = timeout_s, settle_s

    async def show(self, name: str | None) -> None:
        if name is None:
            self.overlay = None
            await self._publish()
            return
        if self._displays() == 0:
            raise ProjectorUnavailable("no /display client is connected")
        pid = next(self._ids)
        fut = asyncio.get_running_loop().create_future()
        self._waiting[pid] = fut
        self.overlay = {"id": pid, "pattern": name, "url": f"/api/vision/patterns/{name}.png"}
        await self._publish()
        try:
            await asyncio.wait_for(fut, self.timeout_s)
        except asyncio.TimeoutError as exc:
            raise ProjectorUnavailable(f"display did not confirm pattern {name}") from exc
        finally:
            self._waiting.pop(pid, None)
        await asyncio.sleep(self.settle_s)

    def ack(self, pid: int) -> None:
        fut = self._waiting.get(pid)
        if fut and not fut.done():
            fut.set_result(True)
