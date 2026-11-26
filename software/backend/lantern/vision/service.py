"""Vision orchestration: identify the surface, measure it, keystone and focus."""

from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np

from ..hardware.servo import Servo
from .camera import Camera, CameraUnavailable
from .calibration import Observation, apply_params, params_to_config, snap_normal, solve as solve_calibration
from .focus import FocusLUT, FocusResult, autofocus, sharpness
from .geometry import Keystone, Plane, fit_plane, solve_keystone, triangulate
from .models import ProCam
from .projector import Projector
from .recognition import Features, MatchResult, Recogniser, SurfaceSignature
from .structured_light import decode, pattern_sequence

Abort = Callable[[], bool]
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")

DEFAULT_VISION: dict[str, Any] = {
    "enabled": True,
    "camera": {"driver": "auto", "width": 1280, "height": 720, "hfov_deg": 66.0, "intrinsics": None},
    "projector": {"width": 1280, "height": 800, "throw_ratio": 1.5, "offset": 1.0},
    # Lantern Head CAD: camera 41.5 mm left of / 12 mm ahead of the projector lens, pitched 11 deg up
    # so its view is centred on the (100 %-offset) projected image.
    "extrinsics": {"camera_center_m": [-0.0415, 0.0, 0.012], "camera_rotation_deg": [-11.0, 0.0, 0.0]},
    "imu_to_projector": [[1, 0, 0], [0, 0, -1], [0, 1, 0]],
    "structured_light": {"min_stripe_px": 8, "min_correspondences": 150},
    "recognition": {"min_inliers": 25, "gravity_gate_deg": 25.0},
    # walls/desks/ceilings are vertical/horizontal: snap measured normals using the IMU's 'up'
    "snap_deg": 25.0,
    "calibration": {"min_observations": 5, "max_observations": 40, "auto": True, "last": None},
    "reuse_calibration_px": 6.0,
    "keystone_margin": 0.03,
    "servo": {"driver": "none", "min_deg": -55, "max_deg": 55},
    "focus": {"enabled": True, "lut": [], "coarse_step_deg": 8.0, "fine_step_deg": 1.5, "seed_span_deg": 10.0},
}


class VisionAborted(Exception):
    pass


@dataclass
class ScanResult:
    plane: Plane
    keystone: Keystone
    correspondences: int
    valid_fraction: float
    mask: np.ndarray
    seconds: float
    drop_bits: int
    cam: np.ndarray | None = None
    proj: np.ndarray | None = None

    def summary(self) -> dict[str, Any]:
        return {"plane": self.plane.to_dict(), "keystone": self.keystone.to_dict(),
                "correspondences": self.correspondences, "valid_fraction": round(self.valid_fraction, 4),
                "seconds": round(self.seconds, 2), "drop_bits": self.drop_bits}


@dataclass
class Decision:
    surface: str | None
    confidence: float
    method: str
    keystone: dict[str, Any] | None = None
    focus_deg: float | None = None
    reused_calibration: bool = False
    match: dict[str, Any] | None = None
    scan: dict[str, Any] | None = None
    focus: dict[str, Any] | None = None
    seconds: float = 0.0
    timings: dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"surface": self.surface, "confidence": round(self.confidence, 3), "method": self.method,
                "keystone": self.keystone, "focus_deg": None if self.focus_deg is None else round(self.focus_deg, 2),
                "reused_calibration": self.reused_calibration, "match": self.match, "scan": self.scan,
                "focus": self.focus, "seconds": round(self.seconds, 2),
                "timings": {k: round(v, 3) for k, v in self.timings.items()}}


def merge_defaults(cfg: dict[str, Any] | None) -> dict[str, Any]:
    import copy
    out = copy.deepcopy(DEFAULT_VISION)
    for k, v in (cfg or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = v
    return out


class VisionService:
    def __init__(self, config_store, camera: Camera, projector: Projector, servo: Servo,
                 gravity: Callable[[], dict[str, float] | None], store_dir: Path | str | None = None,
                 procam: ProCam | None = None, camera_error: str | None = None):
        self.config = config_store
        self.cfg = config_store.data.setdefault("vision", {})
        merged = merge_defaults(self.cfg)
        self.cfg.clear()
        self.cfg.update(merged)
        self.camera, self.projector, self.servo = camera, projector, servo
        self.gravity = gravity
        self.camera_error = camera_error
        self.procam = procam or ProCam.from_config(self.cfg)
        if camera.available and (self.procam.camera.width, self.procam.camera.height) != (camera.width, camera.height):
            self.procam.camera = self.procam.camera.scaled(camera.width, camera.height)
        self.recogniser = Recogniser(**self.cfg["recognition"])
        self.lut = FocusLUT(self.cfg["focus"].get("lut"))
        self.store = Path(store_dir) if store_dir else Path(config_store.path).parent / "surfaces"
        self.library: dict[str, SurfaceSignature] = {}
        if self.store.exists():
            for f in sorted(self.store.glob("*.npz")):
                self.library[f.stem] = SurfaceSignature.load(f.stem, f.read_bytes())
        self.calib_dir = self.store.parent / "calibration"
        self.observations: list[Observation] = []
        if self.calib_dir.exists():
            for f in sorted(self.calib_dir.glob("obs-*.npz")):
                self.observations.append(Observation.from_bytes(f.read_bytes()))
        self._obs_seq = max([int(f.stem.split("-")[1]) for f in self.calib_dir.glob("obs-*.npz")] or [0])
        self.lock = asyncio.Lock()
        self.busy: str | None = None
        self.last_decision: Decision | None = None
        self.last_scan: ScanResult | None = None
        self.last_error: str | None = None
        self._pending: tuple[float, Features, np.ndarray | None, ScanResult | None] | None = None

    # ------------------------------------------------------------------ helpers
    @property
    def ready(self) -> bool:
        return bool(self.cfg.get("enabled")) and self.camera.available

    def status(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.cfg.get("enabled")),
            "ready": self.ready,
            "busy": self.busy,
            "camera": {**self.camera.snapshot(), "error": self.camera_error},
            "servo": self.servo.snapshot(),
            "enrolled": sorted(self.library),
            "pending_enrollment": self._pending is not None,
            "last_decision": self.last_decision.to_dict() if self.last_decision else None,
            "last_error": self.last_error,
            "focus_lut": self.lut.to_list(),
            "calibration": {"observations": len(self.observations),
                            "needed": int(self.cfg["calibration"]["min_observations"]),
                            "last": self.cfg["calibration"].get("last")},
        }

    def _gravity_vec(self) -> np.ndarray | None:
        g = self.gravity()
        if not g:
            return None
        v = np.array([g["x"], g["y"], g["z"]], float)
        n = np.linalg.norm(v)
        return v / n if n > 0.5 else None

    @staticmethod
    def _check(abort: Abort | None) -> None:
        if abort and abort():
            raise VisionAborted()

    async def _shot(self, name: str, abort: Abort | None) -> np.ndarray:
        self._check(abort)
        await self.projector.show(name)
        self._check(abort)
        return await self.camera.capture()

    async def capture_ambient(self, abort: Abort | None = None, frames: int = 2) -> np.ndarray:
        if not self.camera.available:
            raise CameraUnavailable(self.camera_error or "no camera")
        await self.projector.show("black")
        await self.camera.auto_exposure()
        acc = None
        for _ in range(frames):
            self._check(abort)
            f = (await self.camera.capture()).astype(np.float32)
            acc = f if acc is None else acc + f
        return (acc / frames).astype(np.uint8)

    # ------------------------------------------------------------------ measurement
    async def scan(self, abort: Abort | None = None) -> ScanResult:
        if not self.camera.available:
            raise CameraUnavailable(self.camera_error or "no camera")
        t0 = time.perf_counter()
        P = self.procam.projector
        sl = self.cfg["structured_light"]
        seq = pattern_sequence(P.width, P.height, int(sl["min_stripe_px"]))
        await self.projector.show("white")
        await self.camera.lock_exposure()
        frames: dict[str, np.ndarray] = {}
        try:
            for spec in seq:
                frames[spec.name] = await self._shot(spec.name, abort)
        finally:
            await self.camera.auto_exposure()
        corr = None
        for drop in (0, 1, 2):  # a defocused projector blurs the finest stripes first
            corr = decode(frames, P.width, P.height, int(sl["min_stripe_px"]), drop_bits=drop)
            if len(corr.cam) >= int(sl["min_correspondences"]):
                break
        assert corr is not None
        if len(corr.cam) < int(sl["min_correspondences"]):
            raise ValueError(f"structured light decoded only {len(corr.cam)} cells; is the projection visible?")
        res = self._geometry(corr.cam, corr.proj, corr.mask, corr.valid_fraction, drop, record=True)
        res.seconds = time.perf_counter() - t0
        self.last_scan = res
        return res

    def _geometry(self, cam: np.ndarray, proj: np.ndarray, mask: np.ndarray, valid_fraction: float,
                  drop: int, record: bool = False) -> "ScanResult":
        P = self.procam.projector
        pts = triangulate(self.procam, cam, proj)
        plane, inl = fit_plane(pts)
        up = self.procam.up_vector(self.gravity())
        if up is not None:
            plane.normal, plane.kind = snap_normal(plane.normal, up, float(self.cfg["snap_deg"]))
            if record and plane.kind != "free":
                self._add_observation(cam[inl], proj[inl], up, plane.kind)
        ks = solve_keystone(self.procam, plane, pts[inl], up, P.width, P.height, float(self.cfg["keystone_margin"]))
        return ScanResult(plane, ks, len(cam), valid_fraction, mask, 0.0, drop, cam, proj)

    def maybe_autocalibrate(self) -> dict[str, Any] | None:
        """Re-fit the rig once enough scans exist, then again after every 3 new ones."""
        c = self.cfg["calibration"]
        if not c.get("auto", True) or len(self.observations) < int(c["min_observations"]):
            return None
        last_seq = (c.get("last") or {}).get("seq", 0)
        if last_seq and self._obs_seq - last_seq < 3:
            return None
        return self.calibrate()

    def _add_observation(self, cam: np.ndarray, proj: np.ndarray, up: np.ndarray, kind: str) -> None:
        rng = np.random.default_rng(len(cam))
        idx = rng.choice(len(cam), min(len(cam), 300), replace=False)
        ob = Observation(cam[idx].copy(), proj[idx].copy(), up.copy(), kind)
        self.observations.append(ob)
        self.calib_dir.mkdir(parents=True, exist_ok=True)
        self._obs_seq += 1
        (self.calib_dir / f"obs-{self._obs_seq:06d}.npz").write_bytes(ob.to_bytes())
        cap = int(self.cfg["calibration"]["max_observations"])
        files = sorted(self.calib_dir.glob("obs-*.npz"))
        for f in files[: max(0, len(files) - cap)]:
            f.unlink()
        self.observations = self.observations[-cap:]

    def calibrate(self) -> dict[str, Any]:
        """Fit camera rotation, focal lengths and principal point to the stored scans."""
        need = int(self.cfg["calibration"]["min_observations"])
        if len(self.observations) < need:
            raise ValueError(f"need {need} scans of walls/desks/ceilings at varied tilts, have {len(self.observations)}")
        p, info = solve_calibration(self.procam, self.observations)
        info["applied"] = info["rms_normal_error_deg_after"] < info["rms_normal_error_deg_before"]
        if info["applied"]:
            new_cfg = params_to_config(self.cfg, self.procam, p)
            self.procam = apply_params(self.procam, p)
            for k in ("camera", "extrinsics", "projector"):
                self.cfg[k] = new_cfg[k]
        info["at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        info["seq"] = self._obs_seq
        self.cfg["calibration"]["last"] = {k: v for k, v in info.items() if k not in ("cost_before", "cost_after")}
        self.config.save()
        return info

    async def focus(self, distance_m: float | None, mask: np.ndarray | None = None,
                    abort: Abort | None = None) -> FocusResult | None:
        if not (self.servo.available and self.cfg["focus"].get("enabled", True)):
            return None
        fc = self.cfg["focus"]
        await self.projector.show("focus")
        await self.camera.lock_exposure()

        async def move(a: float) -> None:
            self._check(abort)
            await self.servo.move(a)

        async def score() -> float:
            self._check(abort)
            return sharpness(await self.camera.capture(), mask)

        try:
            seed = self.lut.predict(distance_m) if distance_m else None
            res = await autofocus(move, score, self.servo.min_deg, self.servo.max_deg, seed,
                                  float(fc["seed_span_deg"]), float(fc["coarse_step_deg"]), float(fc["fine_step_deg"]))
        finally:
            await self.camera.auto_exposure()
            await self.servo.release()
        if distance_m:
            self.lut.add(distance_m, res.angle_deg)
            fc["lut"] = self.lut.to_list()
            self.config.save()
        return res

    # ------------------------------------------------------------------ decisions
    async def on_settled(self, abort: Abort | None = None) -> Decision:
        async with self.lock:
            self.busy = "identifying"
            try:
                d = await self._on_settled(abort)
                self.last_error = None
                return d
            except VisionAborted:
                raise
            except Exception as exc:
                self.last_error = f"{type(exc).__name__}: {exc}"
                raise
            finally:
                self.busy = None
                try:
                    await self.projector.show(None)
                except Exception:
                    pass

    async def _on_settled(self, abort: Abort | None) -> Decision:
        t0 = time.perf_counter()
        tm: dict[str, float] = {}
        ambient = await self.capture_ambient(abort)
        view = Features.extract(ambient)
        g = self._gravity_vec()
        tm["identify"] = time.perf_counter() - t0
        m = self.recogniser.identify(list(self.library.values()), view, g)
        surfaces = self.config.data["surfaces"]
        stored = (surfaces.get(m.name) or {}).get("vision") if m.name else None
        reuse_px = float(self.cfg["reuse_calibration_px"])
        if (m.name and m.method == "features" and stored and stored.get("keystone")
                and m.view_shift_px is not None and m.view_shift_px <= reuse_px):
            if stored.get("focus_deg") is not None and self.servo.available:
                await self.servo.move(stored["focus_deg"])
                await self.servo.release()
            d = Decision(m.name, m.confidence, m.method, stored["keystone"], stored.get("focus_deg"), True,
                         m.to_dict(), seconds=time.perf_counter() - t0, timings=tm)
            self.last_decision = d
            self._pending = None
            return d
        self.busy = "scanning"
        t1 = time.perf_counter()
        scan = await self.scan(abort)
        tm["scan"] = time.perf_counter() - t1
        cal = self.maybe_autocalibrate()
        if cal and cal.get("applied") and scan.cam is not None:  # re-solve this view with the new rig
            scan = self._geometry(scan.cam, scan.proj, scan.mask, scan.valid_fraction, scan.drop_bits)
            self.last_scan = scan
        if m.name is None:
            m = self.recogniser.identify(list(self.library.values()), view, g, scan.plane.normal,
                                         scan.plane.axis_distance)
        if m.name is None:
            self._pending = (time.time(), view, g, scan)
            d = Decision(None, 0.0, "none", scan.keystone.to_dict(), None, False, m.to_dict(), scan.summary(),
                         seconds=time.perf_counter() - t0, timings=tm)
            self.last_decision = d
            return d
        self.busy = "focusing"
        t2 = time.perf_counter()
        fr = await self.focus(scan.plane.axis_distance, scan.mask, abort)
        tm["focus"] = time.perf_counter() - t2
        self._store_calibration(m.name, view, scan, fr)
        d = Decision(m.name, m.confidence, m.method, scan.keystone.to_dict(), fr.angle_deg if fr else None, False,
                     m.to_dict(), scan.summary(), fr.to_dict() if fr else None, time.perf_counter() - t0, tm)
        self.last_decision = d
        self._pending = None
        return d

    def _store_calibration(self, name: str, view: Features, scan: ScanResult, fr: FocusResult | None) -> None:
        sig = self.library.get(name)
        if sig is not None:
            sig.calib_features = view
            sig.plane_normal = scan.plane.normal
            sig.distance_m = scan.plane.axis_distance
            self._write_sig(sig)
        surf = self.config.data["surfaces"].setdefault(name, {"channel": "clock", "gravity_vector": None})
        prev = surf.get("vision") or {}
        surf["vision"] = {
            "keystone": scan.keystone.to_dict(),
            "plane": scan.plane.to_dict(),
            "distance_m": round(scan.plane.axis_distance, 4),
            "focus_deg": round(fr.angle_deg, 2) if fr else prev.get("focus_deg"),
            "updated": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        self.config.save()

    def _write_sig(self, sig: SurfaceSignature) -> None:
        self.store.mkdir(parents=True, exist_ok=True)
        (self.store / f"{sig.name}.npz").write_bytes(sig.save())

    async def enroll(self, name: str, channel: str = "clock", abort: Abort | None = None) -> Decision:
        if not NAME_RE.match(name):
            raise ValueError("surface names are 1-32 chars of a-z, 0-9, _ or -, starting with a letter or digit")
        async with self.lock:
            self.busy = "enrolling"
            try:
                t0 = time.perf_counter()
                pend = self._pending if self._pending and time.time() - self._pending[0] < 120 else None
                if pend:
                    _, view, g, scan = pend
                else:
                    ambient = await self.capture_ambient(abort)
                    view, g = Features.extract(ambient), self._gravity_vec()
                    scan = await self.scan(abort)
                assert scan is not None
                if len(view.pts) < self.recogniser.min_inliers:
                    note = "few visual features: recognition will rely on gravity + geometry"
                else:
                    note = None
                sig = SurfaceSignature(name, view, g, scan.plane.normal, scan.plane.axis_distance, view)
                self.library[name] = sig
                self._write_sig(sig)
                surf = self.config.data["surfaces"].setdefault(name, {"channel": channel, "gravity_vector": None})
                if name not in ("desk", "wall", "ceiling") or "channel" not in surf:
                    surf["channel"] = channel
                surf["gravity_vector"] = None if g is None else [round(float(v), 5) for v in g]
                fr = await self.focus(scan.plane.axis_distance, scan.mask, abort)
                self._store_calibration(name, view, scan, fr)
                self._pending = None
                d = Decision(name, 1.0, "enrolled", scan.keystone.to_dict(), fr.angle_deg if fr else None, False,
                             {"note": note, "features": int(len(view.pts))}, scan.summary(),
                             fr.to_dict() if fr else None, time.perf_counter() - t0)
                self.last_decision = d
                return d
            finally:
                self.busy = None
                try:
                    await self.projector.show(None)
                except Exception:
                    pass

    def forget(self, name: str) -> bool:
        existed = self.library.pop(name, None) is not None
        f = self.store / f"{name}.npz"
        if f.exists():
            f.unlink()
        surf = self.config.data["surfaces"].get(name)
        if surf is not None:
            surf.pop("vision", None)
            if name not in ("desk", "wall", "ceiling"):
                self.config.data["surfaces"].pop(name)
            self.config.save()
            existed = True
        return existed

    async def preview_jpeg(self) -> bytes:
        if not self.camera.available:
            raise CameraUnavailable(self.camera_error or "no camera")
        async with self.lock:
            frame = await self.camera.capture()
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        return buf.tobytes()
