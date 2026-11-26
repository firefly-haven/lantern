from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Callable

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .config import ConfigStore
from .hardware.imu import ImuMonitor
from .runtime import LanternRuntime

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = ROOT / "config" / "lantern.yaml"
DEFAULT_STATIC_PATH = ROOT / "frontend" / "dist"
CHANNELS = {"clock", "status", "calibration"}

# (config, projector, gravity_provider) -> VisionService
VisionFactory = Callable[[ConfigStore, Any, Callable[[], Any]], Any]


class MovementRequest(BaseModel):
    moving: bool


class PoseRequest(BaseModel):
    pose: str


class ChannelRequest(BaseModel):
    channel: str


class EnrollRequest(BaseModel):
    name: str
    channel: str = "clock"


class SocketHub:
    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self.displays: set[WebSocket] = set()

    async def broadcast(self, event: dict[str, Any]) -> None:
        stale: list[WebSocket] = []
        for client in list(self.clients):
            try:
                await client.send_json(event)
            except Exception:
                stale.append(client)
        for client in stale:
            self.clients.discard(client)
            self.displays.discard(client)


def build_hardware_vision(config: ConfigStore, projector, gravity):
    """Open the real camera + focus servo. Never raises: missing hardware leaves vision not ready."""
    from .hardware.servo import open_servo
    from .vision.camera import open_camera
    from .vision.service import VisionService, merge_defaults

    cfg = merge_defaults(config.data.get("vision"))
    if not cfg.get("enabled"):
        return None
    if cfg["camera"].get("driver") in ("sim", "sim-display"):
        # Development: a simulated camera looking at a simulated wall. "sim-display" also drives the
        # real /display page so the browser handshake and keystone warp can be checked end to end.
        from .vision import sim

        world = sim.SimWorld(sim.default_rig((int(cfg["camera"]["width"]), int(cfg["camera"]["height"]))),
                             sim.wall(1.6), sim.Pose(yaw=12, pitch=6))
        proj = sim.TeeProjector(projector, world) if cfg["camera"]["driver"] == "sim-display" else sim.SimProjector(world)
        return VisionService(config, sim.SimCamera(world), proj, sim.SimServo(world),
                             world.accel_g, procam=world.procam)
    camera, err = open_camera(cfg["camera"])
    return VisionService(config, camera, projector, open_servo(cfg["servo"]), gravity, camera_error=err)


def create_app(
    config_path: Path | str = DEFAULT_CONFIG_PATH,
    static_path: Path | str = DEFAULT_STATIC_PATH,
    settle_ms: int | None = None,
    imu_monitor: ImuMonitor | None = None,
    vision_factory: VisionFactory | None = None,
) -> FastAPI:
    monitor = imu_monitor or ImuMonitor()
    config = ConfigStore(config_path)
    runtime = LanternRuntime(config, settle_ms=settle_ms, imu_snapshot=monitor.snapshot)
    hub = SocketHub()
    runtime.set_publisher(hub.broadcast)

    from .vision.projector import DisplayProjector

    projector = DisplayProjector(runtime.emit, lambda: len(hub.displays))

    def gravity():
        imu = monitor.snapshot()
        return imu.get("accel_g") if imu.get("connected") else None

    if vision_factory is not None:
        runtime.vision = vision_factory(config, projector, gravity)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await monitor.start()
        if vision_factory is None:
            runtime.vision = await asyncio.to_thread(build_hardware_vision, config, projector, gravity)

        async def motion_loop():
            while True:
                await runtime.imu_tick(monitor.snapshot())
                await asyncio.sleep(0.05)

        motion = asyncio.create_task(motion_loop())
        try:
            yield
        finally:
            motion.cancel()
            await monitor.stop()
            if runtime.vision is not None:
                runtime.vision.camera.close()

    app = FastAPI(title="Lantern", version="0.2.0", lifespan=lifespan)
    app.state.runtime = runtime
    app.state.projector = projector

    def need_vision():
        if runtime.vision is None:
            raise HTTPException(status_code=409, detail="Vision is disabled")
        return runtime.vision

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": "0.2.0"}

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

    @app.post("/api/simulate/settle")
    async def simulate_settle() -> dict[str, Any]:
        """Settle and let the camera decide which surface this is."""
        need_vision()
        return await runtime.settle_vision()

    @app.put("/api/surfaces/{surface}/channel")
    async def assign_channel(surface: str, request: ChannelRequest) -> dict[str, Any]:
        if request.channel not in CHANNELS:
            raise HTTPException(status_code=422, detail="Unsupported channel")
        try:
            return await runtime.assign_channel(surface, request.channel)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Unknown surface") from exc

    # ---------------------------------------------------------------- vision
    @app.get("/api/vision/status")
    async def vision_status() -> dict[str, Any]:
        return runtime.snapshot()["vision"]

    @app.get("/api/vision/patterns/{name}.png")
    async def vision_pattern(name: str) -> Response:
        import cv2

        from .vision.structured_light import render_pattern

        v = need_vision()
        P = v.procam.projector
        try:
            img = render_pattern(name, P.width, P.height, int(v.cfg["structured_light"]["min_stripe_px"]))
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=404, detail="Unknown pattern") from exc
        ok, buf = cv2.imencode(".png", img, [cv2.IMWRITE_PNG_COMPRESSION, 1])
        return Response(buf.tobytes(), media_type="image/png", headers={"Cache-Control": "max-age=86400"})

    @app.post("/api/vision/scan")
    async def vision_scan() -> dict[str, Any]:
        v = need_vision()
        try:
            async with v.lock:
                v.busy = "scanning"
                try:
                    res = await v.scan()
                finally:
                    v.busy = None
                    await v.projector.show(None)
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"{type(exc).__name__}: {exc}") from exc
        if runtime.state == "DISPLAYING":
            runtime.warp = res.keystone.css_matrix3d()
            await runtime.emit()
        return res.summary()

    @app.post("/api/vision/autofocus")
    async def vision_autofocus() -> dict[str, Any]:
        v = need_vision()
        if not v.servo.available:
            raise HTTPException(status_code=409, detail="No focus servo configured")
        distance = v.last_scan.plane.axis_distance if v.last_scan else None
        mask = v.last_scan.mask if v.last_scan else None
        try:
            async with v.lock:
                v.busy = "focusing"
                try:
                    res = await v.focus(distance, mask)
                finally:
                    v.busy = None
                    await v.projector.show(None)
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"{type(exc).__name__}: {exc}") from exc
        await runtime.emit()
        return res.to_dict() if res else {}

    @app.post("/api/vision/calibrate")
    async def vision_calibrate() -> dict[str, Any]:
        v = need_vision()
        try:
            async with v.lock:
                info = await asyncio.to_thread(v.calibrate)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        await runtime.emit()
        return info

    @app.post("/api/vision/surfaces")
    async def vision_enroll(request: EnrollRequest) -> dict[str, Any]:
        need_vision()
        if request.channel not in CHANNELS:
            raise HTTPException(status_code=422, detail="Unsupported channel")
        try:
            return await runtime.enroll(request.name, request.channel)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"{type(exc).__name__}: {exc}") from exc

    @app.delete("/api/vision/surfaces/{name}")
    async def vision_forget(name: str) -> dict[str, Any]:
        v = need_vision()
        if not v.forget(name):
            raise HTTPException(status_code=404, detail="Unknown surface")
        if runtime.pose == name:
            runtime.state = "UNKNOWN_SURFACE"
            runtime._blank()
        await runtime.emit()
        return runtime.snapshot()

    @app.get("/api/vision/camera.jpg")
    async def vision_camera() -> Response:
        v = need_vision()
        try:
            data = await v.preview_jpeg()
        except Exception as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket) -> None:
        await websocket.accept()
        is_display = websocket.query_params.get("role") == "display"
        hub.clients.add(websocket)
        if is_display:
            hub.displays.add(websocket)
        await websocket.send_json(runtime.snapshot())
        try:
            while True:
                text = await websocket.receive_text()
                try:
                    msg = json.loads(text)
                except ValueError:
                    continue
                if is_display and msg.get("type") == "pattern_ack":
                    projector.ack(int(msg.get("id", -1)))
        except WebSocketDisconnect:
            hub.clients.discard(websocket)
            hub.displays.discard(websocket)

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
