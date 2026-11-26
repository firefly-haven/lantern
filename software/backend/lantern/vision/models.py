"""Projector-camera geometry model.

Frames (OpenCV convention, metres): the *projector frame* has its origin at the projector
lens, x right, y down, z along the optical axis (out of the lens).  The camera frame is
related by ``X_cam = R @ X_proj + t``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np


@dataclass
class Intrinsics:
    width: int
    height: int
    fx: float
    fy: float
    cx: float
    cy: float
    dist: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0, 0.0, 0.0])

    @property
    def K(self) -> np.ndarray:
        return np.array([[self.fx, 0, self.cx], [0, self.fy, self.cy], [0, 0, 1]], dtype=np.float64)

    def scaled(self, width: int, height: int) -> "Intrinsics":
        sx, sy = width / self.width, height / self.height
        return Intrinsics(width, height, self.fx * sx, self.fy * sy, self.cx * sx, self.cy * sy, list(self.dist))

    @classmethod
    def from_hfov(cls, width: int, height: int, hfov_deg: float) -> "Intrinsics":
        f = (width / 2) / math.tan(math.radians(hfov_deg) / 2)
        return cls(width, height, f, f, width / 2, height / 2)

    def to_dict(self) -> dict[str, Any]:
        return {"width": self.width, "height": self.height, "fx": self.fx, "fy": self.fy,
                "cx": self.cx, "cy": self.cy, "dist": list(self.dist)}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Intrinsics":
        return cls(int(d["width"]), int(d["height"]), float(d["fx"]), float(d["fy"]),
                   float(d["cx"]), float(d["cy"]), list(d.get("dist") or [0, 0, 0, 0, 0]))


def projector_intrinsics(width: int = 1280, height: int = 800, throw_ratio: float = 1.5,
                         offset: float = 1.0) -> Intrinsics:
    """Dell M110: throw ratio 1.5, 100 % offset (the image's bottom edge sits on the lens axis)."""
    f = width * throw_ratio
    cy = height / 2 + offset * height / 2
    return Intrinsics(width, height, f, f, width / 2, cy)


def rotation_from_euler_deg(rx: float, ry: float, rz: float) -> np.ndarray:
    ax, ay, az = (math.radians(v) for v in (rx, ry, rz))
    Rx = np.array([[1, 0, 0], [0, math.cos(ax), -math.sin(ax)], [0, math.sin(ax), math.cos(ax)]])
    Ry = np.array([[math.cos(ay), 0, math.sin(ay)], [0, 1, 0], [-math.sin(ay), 0, math.cos(ay)]])
    Rz = np.array([[math.cos(az), -math.sin(az), 0], [math.sin(az), math.cos(az), 0], [0, 0, 1]])
    return Rz @ Ry @ Rx


@dataclass
class ProCam:
    projector: Intrinsics
    camera: Intrinsics
    R: np.ndarray  # projector -> camera rotation
    t: np.ndarray  # projector -> camera translation (metres)
    imu_to_projector: np.ndarray  # maps an IMU-frame vector into the projector frame

    @property
    def camera_center(self) -> np.ndarray:
        """Camera optical centre expressed in the projector frame."""
        return -self.R.T @ self.t

    def up_vector(self, accel_g: dict[str, float] | None) -> np.ndarray | None:
        """World 'up' in the projector frame from an accelerometer reading at rest."""
        if not accel_g:
            return None
        a = np.array([accel_g["x"], accel_g["y"], accel_g["z"]], dtype=np.float64)
        n = np.linalg.norm(a)
        if n < 0.5:  # free fall / garbage
            return None
        v = self.imu_to_projector @ (a / n)
        return v / np.linalg.norm(v)

    @classmethod
    def from_config(cls, cfg: dict[str, Any]) -> "ProCam":
        p = cfg.get("projector", {})
        proj = projector_intrinsics(int(p.get("width", 1280)), int(p.get("height", 800)),
                                    float(p.get("throw_ratio", 1.5)), float(p.get("offset", 1.0)))
        c = cfg.get("camera", {})
        if c.get("intrinsics"):
            cam = Intrinsics.from_dict(c["intrinsics"])
        else:
            cam = Intrinsics.from_hfov(int(c.get("width", 1280)), int(c.get("height", 720)),
                                       float(c.get("hfov_deg", 66.0)))
        e = cfg.get("extrinsics", {})
        # Camera centre in the projector frame. CAD (Lantern Head v3): camera lens 41.5 mm to
        # the left of the projector lens (seen from behind), same height, ~12 mm further forward.
        C = np.array(e.get("camera_center_m", [-0.0415, 0.0, 0.012]), dtype=np.float64)
        R = rotation_from_euler_deg(*e.get("camera_rotation_deg", [0.0, 0.0, 0.0]))
        t = -R @ C
        M = np.array(cfg.get("imu_to_projector", [[1, 0, 0], [0, 0, -1], [0, 1, 0]]), dtype=np.float64)
        return cls(proj, cam, R, t, M)
