"""Physically-motivated projector-camera simulator used by the tests and `vision.camera: sim`.

Renders what the camera sees: surface albedo x (ambient + projector light), where the projector
image is defocused according to the focus-servo error, plus sensor noise and 8-bit quantisation.
"""

from __future__ import annotations

import asyncio
import math
from dataclasses import dataclass, field

import cv2
import numpy as np

from ..hardware.servo import Servo
from .camera import Camera
from .models import Intrinsics, ProCam, rotation_from_euler_deg
from .projector import Projector
from .structured_light import render_pattern


def texture(kind: str, seed: int = 0, size: int = 1024) -> np.ndarray:
    rng = np.random.default_rng(seed)
    if kind == "plain":  # painted wall: almost no texture
        base = 0.78 + 0.01 * cv2.GaussianBlur(rng.standard_normal((size, size)).astype(np.float32), (0, 0), 6)
        return np.clip(base, 0, 1).astype(np.float32)
    img = np.zeros((size, size), np.float32)
    for octave, w in ((8, 0.5), (32, 0.3), (128, 0.2)):  # multi-scale noise
        n = rng.random((octave, octave)).astype(np.float32)
        img += w * cv2.resize(n, (size, size), interpolation=cv2.INTER_CUBIC)
    for _ in range(40 if kind == "poster" else 12):  # posters, frames, objects
        x0, y0 = rng.integers(0, size - 60, 2)
        w, h = rng.integers(20, 220, 2)
        v = float(rng.random())
        if rng.random() < 0.5:
            cv2.rectangle(img, (int(x0), int(y0)), (int(x0 + w), int(y0 + h)), v, -1)
        else:
            cv2.circle(img, (int(x0), int(y0)), int(w // 3), v, int(rng.integers(2, 10)))
    img = (img - img.min()) / (np.ptp(img) + 1e-6)
    return (0.15 + 0.8 * img).astype(np.float32)


@dataclass
class Pose:
    """Projector orientation in the world (X right, Y forward, Z up), degrees."""
    yaw: float = 0.0
    pitch: float = 0.0  # +up
    roll: float = 0.0

    def world_to_projector(self) -> np.ndarray:
        Rw = rotation_from_euler_deg(0, 0, self.yaw) @ rotation_from_euler_deg(self.pitch, 0, 0) @ \
            rotation_from_euler_deg(0, self.roll, 0)
        f = Rw @ np.array([0.0, 1.0, 0.0])
        r = Rw @ np.array([1.0, 0.0, 0.0])
        d = Rw @ np.array([0.0, 0.0, -1.0])
        return np.stack([r, d, f])  # rows: projector x, y, z in world coordinates


@dataclass
class Surface:
    name: str
    point_w: np.ndarray      # point on the plane (world)
    normal_w: np.ndarray     # unit normal facing the projector (world)
    tex: np.ndarray
    texels_per_m: float = 400.0
    half_extent_m: tuple[float, float] | None = None  # finite surface (e.g. a wall that ends)


def wall(distance: float = 1.5, kind: str = "poster", seed: int = 1, **kw) -> Surface:
    return Surface("wall", np.array([0, distance, 0.0]), np.array([0, -1.0, 0]), texture(kind, seed), **kw)


def ceiling(height: float = 1.6, kind: str = "plain", seed: int = 2, **kw) -> Surface:
    return Surface("ceiling", np.array([0, 0, height]), np.array([0, 0, -1.0]), texture(kind, seed), **kw)


def desk(depth: float = 0.9, kind: str = "wood", seed: int = 3, **kw) -> Surface:
    return Surface("desk", np.array([0, 0, -depth]), np.array([0, 0, 1.0]), texture(kind, seed), **kw)


def focus_optimum(distance_m: float) -> float:
    """Servo angle that focuses at a distance: linear in 1/d across the M110's 0.97-2.58 m range."""
    a, b = 1 / 0.97, 1 / 2.58
    return -45 + 90 * (a - 1 / distance_m) / (a - b)


@dataclass
class SimWorld:
    procam: ProCam                      # ground-truth rig
    surface: Surface
    pose: Pose = field(default_factory=Pose)
    ambient: float = 0.25
    gain: float = 0.7
    noise: float = 0.008
    blur_px_per_deg: float = 0.06
    blur_floor_px: float = 0.4
    seed: int = 0
    pattern: np.ndarray | None = None
    servo_deg: float = 0.0
    frames: int = 0

    def __post_init__(self):
        self.rng = np.random.default_rng(self.seed)
        self._cache_key = None

    # ---- geometry in the projector frame ----
    def plane_proj(self) -> tuple[np.ndarray, np.ndarray]:
        W = self.pose.world_to_projector()
        return W @ self.surface.point_w, W @ self.surface.normal_w

    def up_proj(self) -> np.ndarray:
        return self.pose.world_to_projector() @ np.array([0, 0, 1.0])

    def accel_g(self) -> dict[str, float]:
        a = self.procam.imu_to_projector.T @ self.up_proj()
        return {"x": float(a[0]), "y": float(a[1]), "z": float(a[2])}

    def axis_distance(self) -> float:
        p, n = self.plane_proj()
        return float((p @ n) / n[2])

    def _maps(self):
        key = (self.pose.yaw, self.pose.pitch, self.pose.roll, id(self.surface))
        if key == self._cache_key:
            return self._m
        cam: Intrinsics = self.procam.camera
        uu, vv = np.meshgrid(np.arange(cam.width, dtype=np.float64), np.arange(cam.height, dtype=np.float64))
        d = np.linalg.inv(cam.K) @ np.stack([uu.ravel(), vv.ravel(), np.ones(uu.size)])
        d = (self.procam.R.T @ d).T
        C = self.procam.camera_center
        p0, n = self.plane_proj()
        lam = ((p0 - C) @ n) / (d @ n)
        X = C + d * lam[:, None]
        ok = lam > 0
        W = self.pose.world_to_projector()
        s = self.surface
        e2w = np.array([0, 0, 1.0]) if abs(s.normal_w[2]) < 0.7 else np.array([0, 1.0, 0])
        e1w = np.cross(e2w, s.normal_w)
        e1, e2 = W @ e1w, W @ e2w
        a, b = (X - p0) @ e1, (X - p0) @ e2
        if s.half_extent_m:
            ok &= (np.abs(a) < s.half_extent_m[0]) & (np.abs(b) < s.half_extent_m[1])
        th, tw = s.tex.shape
        tx = (a * s.texels_per_m + tw / 2).astype(np.float32).reshape(cam.height, cam.width)
        ty = (-b * s.texels_per_m + th / 2).astype(np.float32).reshape(cam.height, cam.width)
        P = self.procam.projector
        xp = (P.K @ X.T).T
        with np.errstate(divide="ignore", invalid="ignore"):
            px = (xp[:, 0] / xp[:, 2]).astype(np.float32).reshape(cam.height, cam.width)
            py = (xp[:, 1] / xp[:, 2]).astype(np.float32).reshape(cam.height, cam.width)
        ok = ok.reshape(cam.height, cam.width) & np.isfinite(px) & (xp[:, 2].reshape(cam.height, cam.width) > 0)
        albedo = cv2.remap(s.tex, tx, ty, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
        self._m = (albedo, np.nan_to_num(px, nan=-1e4), np.nan_to_num(py, nan=-1e4), ok)
        self._cache_key = key
        return self._m

    def render(self) -> np.ndarray:
        albedo, px, py, ok = self._maps()
        light = np.full(albedo.shape, self.ambient, np.float32)
        if self.pattern is not None:
            sigma = self.blur_floor_px + self.blur_px_per_deg * abs(self.servo_deg - focus_optimum(self.axis_distance()))
            pat = self.pattern.astype(np.float32) / 255.0
            pat = cv2.GaussianBlur(pat, (0, 0), sigma) if sigma > 0.3 else pat
            light += self.gain * cv2.remap(pat, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        img = np.where(ok, albedo * light, 0.01)
        img = img + self.noise * self.rng.standard_normal(img.shape).astype(np.float32)
        self.frames += 1
        return np.clip(img * 255 + 0.5, 0, 255).astype(np.uint8)


class SimCamera(Camera):
    available = True

    def __init__(self, world: SimWorld, frame_s: float = 0.0):
        self.world = world
        self.frame_s = frame_s
        self.width, self.height = world.procam.camera.width, world.procam.camera.height

    async def capture(self) -> np.ndarray:
        # like a real sensor: rendering happens off the event loop (plus optional frame latency)
        frame = await asyncio.to_thread(self.world.render)
        if self.frame_s:
            await asyncio.sleep(self.frame_s)
        return frame


class SimProjector(Projector):
    def __init__(self, world: SimWorld, min_stripe_px: int = 8):
        self.world = world
        self.min_stripe_px = min_stripe_px
        self.overlay = None
        self.shown: list[str] = []

    async def show(self, name: str | None) -> None:
        P = self.world.procam.projector
        self.overlay = None if name is None else {"pattern": name}
        self.world.pattern = None if name is None else render_pattern(name, P.width, P.height, self.min_stripe_px)
        if name:
            self.shown.append(name)


class TeeProjector(Projector):
    """Drives the real /display page (DisplayProjector) and mirrors each pattern into the simulated
    scene, so the browser handshake, overlay and keystone warp can be exercised without hardware."""

    def __init__(self, inner: Projector, world: SimWorld, min_stripe_px: int = 8):
        self.inner, self.mirror = inner, SimProjector(world, min_stripe_px)

    @property
    def overlay(self):  # type: ignore[override]
        return self.inner.overlay

    @overlay.setter
    def overlay(self, value):
        self.inner.overlay = value

    async def show(self, name: str | None) -> None:
        await self.inner.show(name)
        await self.mirror.show(name)


class SimServo(Servo):
    available = True

    def __init__(self, world: SimWorld, backlash_deg: float = 0.0, **kw):
        super().__init__(**kw)
        self.world = world
        self.backlash = backlash_deg
        self.moves = 0

    async def move(self, angle: float) -> None:
        angle = max(self.min_deg, min(self.max_deg, float(angle)))
        if self.angle is not None and self.backlash:
            # dead band: reversing direction loses `backlash` degrees at the focus tab
            prev = self.world.servo_deg
            if angle < (self.angle or 0):
                self.world.servo_deg = min(prev, angle + self.backlash / 2)
            else:
                self.world.servo_deg = max(prev, angle - self.backlash / 2)
        else:
            self.world.servo_deg = angle
        self.angle = angle
        self.moves += 1


def default_rig(camera_size: tuple[int, int] = (960, 540)) -> ProCam:
    from .models import ProCam
    rig = ProCam.from_config({"camera": {"width": camera_size[0], "height": camera_size[1], "hfov_deg": 66.0},
                              "extrinsics": {"camera_rotation_deg": [-11.0, 0.0, 0.0]}})
    return rig


def perturbed(procam: ProCam, dpos_mm: tuple[float, float, float] = (1, -1, 1),
              drot_deg: tuple[float, float, float] = (0.4, -0.3, 0.2), dfocal: float = 0.01) -> ProCam:
    """A miscalibrated copy (what the service believes) of a ground-truth rig."""
    import copy
    pc = copy.deepcopy(procam)
    C = procam.camera_center + np.array(dpos_mm) / 1000
    pc.R = rotation_from_euler_deg(*drot_deg) @ procam.R
    pc.t = -pc.R @ C
    pc.camera.fx *= 1 + dfocal
    pc.camera.fy *= 1 + dfocal
    return pc


__all__ = ["SimWorld", "SimCamera", "SimProjector", "SimServo", "Pose", "Surface", "wall", "ceiling", "desk",
           "texture", "focus_optimum", "default_rig", "perturbed", "math"]
