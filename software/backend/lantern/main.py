from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import ConfigStore
from .hardware.imu import ImuMonitor
from .runtime import LanternRuntime

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = ROOT / "config" / "lantern.yaml"
DEFAULT_STATIC_PATH = ROOT / "frontend" / "dist"


class MovementRequest(BaseModel):
    moving: bool


class PoseRequest(BaseModel):
    pose: str


class ChannelRequest(BaseModel):
    channel: str


class SocketHub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()

    async def broadcast(self, event: dict[str, Any]) -> None:
        stale: list[WebSocket] = []
        for client in self.clients:
            try:
                await client.send_json(event)
            except Exception:
                stale.append(client)
        for client in stale:
            self.clients.discard(client)


def create_app(
    config_path: Path | str = DEFAULT_CONFIG_PATH,
    static_path: Path | str = DEFAULT_STATIC_PATH,
    settle_ms: int | None = None,
    imu_monitor: ImuMonitor | None = None,
) -> FastAPI:
    monitor = imu_monitor or ImuMonitor()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await monitor.start()
        try:
            yield
        finally:
            await monitor.stop()

    app = FastAPI(title="Lantern", version="0.1.0", lifespan=lifespan)
    config = ConfigStore(config_path)
    runtime = LanternRuntime(config, settle_ms=settle_ms, imu_snapshot=monitor.snapshot)
    hub = SocketHub()
    runtime.set_publisher(hub.broadcast)
    app.state.runtime = runtime

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": "0.1.0"}

    @app.get("/api/state")
    async def get_state() -> dict[str, Any]:
        return runtime.snapshot()

    @app.post("/api/simulate/movement")
    async def simulate_movement(request: MovementRequest) -> dict[str, Any]:
        return await runtime.set_moving(request.moving)

    @app.post("/api/simulate/pose")
    async def simulate_pose(request: PoseRequest) -> dict[str, Any]:
        if request.pose not in {*config.data["surfaces"], "unknown"}:
            raise HTTPException(status_code=422, detail="Unsupported simulated pose")
        return await runtime.settle_at(request.pose)

    @app.put("/api/surfaces/{surface}/channel")
    async def assign_channel(surface: str, request: ChannelRequest) -> dict[str, Any]:
        if request.channel not in {"clock", "status", "calibration"}:
            raise HTTPException(status_code=422, detail="Unsupported channel")
        try:
            return await runtime.assign_channel(surface, request.channel)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Unknown surface") from exc

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket) -> None:
        await websocket.accept()
        hub.clients.add(websocket)
        await websocket.send_json(runtime.snapshot())
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            hub.clients.discard(websocket)

    static_dir = Path(static_path)
    if static_dir.exists():
        assets = static_dir / "assets"
        if assets.exists():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/display")
        @app.get("/control")
        async def spa() -> FileResponse:
            return FileResponse(static_dir / "index.html")

        @app.get("/")
        async def root() -> RedirectResponse:
            return RedirectResponse("/display")

    return app


app = create_app()
