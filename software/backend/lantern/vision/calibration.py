"""Self-calibration of the projector-camera rig from ordinary scans.

The camera sits only ~41 mm from the projector lens, so triangulated surface orientation is
very sensitive to the rig parameters (1 % focal error ~ 20 deg of tilt). Rooms, however, are
built from horizontal (desk, floor, ceiling) and vertical (wall) planes, and the IMU says where
'up' is. Each scan therefore yields known-normal constraints; with a handful of scans at
different tilts a small Levenberg-Marquardt fit recovers camera rotation, focal lengths and
principal point.
"""

from __future__ import annotations

import copy
import io
from dataclasses import dataclass
from typing import Any

import numpy as np

from .geometry import plane_normal_lsq, triangulate
from .models import ProCam, rotation_from_euler_deg

PARAMS = ["rx_deg", "ry_deg", "rz_deg", "log_fc", "log_fp", "dcx_px", "dcy_px"]


def snap_normal(normal: np.ndarray, up: np.ndarray, snap_deg: float) -> tuple[np.ndarray, str]:
    """Snap a measured normal (pointing at the projector) to horizontal/vertical when close."""
    c = float(normal @ up)
    ang_to_up = np.degrees(np.arccos(np.clip(abs(c), -1, 1)))
    if ang_to_up <= snap_deg:
        return (up if c > 0 else -up).copy(), ("floor" if c > 0 else "ceiling")
    if abs(90 - ang_to_up) <= snap_deg:
        h = normal - c * up
        return h / np.linalg.norm(h), "wall"
    return normal, "free"


@dataclass
class Observation:
    cam: np.ndarray   # (N, 2)
    proj: np.ndarray  # (N, 2)
    up: np.ndarray    # projector-frame up (unit)
    kind: str         # floor | ceiling | wall

    def to_bytes(self) -> bytes:
        b = io.BytesIO()
        np.savez_compressed(b, cam=self.cam, proj=self.proj, up=self.up, kind=np.array(self.kind))
        return b.getvalue()

    @classmethod
    def from_bytes(cls, data: bytes) -> "Observation":
        z = np.load(io.BytesIO(data))
        return cls(z["cam"], z["proj"], z["up"], str(z["kind"]))


def apply_params(base: ProCam, p: np.ndarray) -> ProCam:
    pc = copy.deepcopy(base)
    C = base.camera_center
    pc.R = rotation_from_euler_deg(*p[:3]) @ base.R
    pc.t = -pc.R @ C
    sc, sp = np.exp(p[3]), np.exp(p[4])
    pc.camera.fx, pc.camera.fy = base.camera.fx * sc, base.camera.fy * sc
    pc.camera.cx, pc.camera.cy = base.camera.cx + p[5], base.camera.cy + p[6]
    pc.projector.fx, pc.projector.fy = base.projector.fx * sp, base.projector.fy * sp  # throw ratio
    return pc


def plane_normal(procam: ProCam, cam: np.ndarray, proj: np.ndarray) -> np.ndarray:
    X = triangulate(procam, cam, proj)
    c, n = plane_normal_lsq(X)
    return n if n @ (-c) > 0 else -n


def residuals(base: ProCam, p: np.ndarray, obs: list[Observation]) -> np.ndarray:
    pc = apply_params(base, p)
    r = []
    for o in obs:
        n = plane_normal(pc, o.cam, o.proj)
        if o.kind == "floor":
            r.extend(np.cross(n, o.up))
        elif o.kind == "ceiling":
            r.extend(np.cross(n, -o.up))
        else:
            r.append(float(n @ o.up))
    r.extend(0.02 * np.array([p[0], p[1], p[2], 20 * p[3], 20 * p[4], p[5] / 50, p[6] / 50]))  # weak prior
    return np.array(r)


def solve(base: ProCam, obs: list[Observation], iters: int = 40) -> tuple[np.ndarray, dict[str, Any]]:
    p = np.zeros(len(PARAMS))
    lam = 1e-2
    r = residuals(base, p, obs)
    cost0 = cost = float(r @ r)
    steps = np.array([0.02, 0.02, 0.02, 2e-4, 2e-4, 0.5, 0.5])
    for _ in range(iters):
        J = np.empty((len(r), len(p)))
        for k in range(len(p)):
            dp = np.zeros_like(p)
            dp[k] = steps[k]
            J[:, k] = (residuals(base, p + dp, obs) - r) / steps[k]
        A = J.T @ J
        g = J.T @ r
        improved = False
        for _ in range(8):
            delta = -np.linalg.solve(A + lam * np.diag(np.diag(A) + 1e-9), g)
            r_new = residuals(base, p + delta, obs)
            c_new = float(r_new @ r_new)
            if c_new < cost:
                p, r, cost = p + delta, r_new, c_new
                lam = max(lam / 3, 1e-7)
                improved = True
                break
            lam *= 4
        if not improved or np.max(np.abs(delta / steps)) < 1e-3:
            break
    def rms_deg(pp):
        pc = apply_params(base, pp)
        errs = []
        for o in obs:
            n = plane_normal(pc, o.cam, o.proj)
            if o.kind == "wall":
                errs.append(abs(90 - np.degrees(np.arccos(np.clip(n @ o.up, -1, 1)))))
            else:
                target = o.up if o.kind == "floor" else -o.up
                errs.append(np.degrees(np.arccos(np.clip(n @ target, -1, 1))))
        return float(np.sqrt(np.mean(np.square(errs))))
    info = {"observations": len(obs), "kinds": {k: sum(o.kind == k for o in obs) for k in ("floor", "ceiling", "wall")},
            "rms_normal_error_deg_before": round(rms_deg(np.zeros_like(p)), 3),
            "rms_normal_error_deg_after": round(rms_deg(p), 3),
            "cost_before": cost0, "cost_after": cost,
            "params": {k: round(float(v), 6) for k, v in zip(PARAMS, p)}}
    return p, info


def params_to_config(base_cfg: dict[str, Any], base: ProCam, p: np.ndarray) -> dict[str, Any]:
    """Persist the calibrated rig as explicit intrinsics + extrinsics."""
    pc = apply_params(base, p)
    R = pc.R
    # recover XYZ euler (R = Rz Ry Rx) for the config
    ry = float(np.degrees(np.arcsin(-np.clip(R[2, 0], -1, 1))))
    rx = float(np.degrees(np.arctan2(R[2, 1], R[2, 2])))
    rz = float(np.degrees(np.arctan2(R[1, 0], R[0, 0])))
    out = copy.deepcopy(base_cfg)
    out["camera"]["intrinsics"] = pc.camera.to_dict()
    out["extrinsics"]["camera_rotation_deg"] = [round(rx, 5), round(ry, 5), round(rz, 5)]
    out["projector"]["throw_ratio"] = round(pc.projector.fx / pc.projector.width, 6)
    return out
