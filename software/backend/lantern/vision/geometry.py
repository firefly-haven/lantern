"""Triangulation, plane fitting and keystone (largest upright rectangle) solving."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

from .models import ProCam


@dataclass
class Plane:
    normal: np.ndarray  # unit, points back toward the projector
    point: np.ndarray   # a point on the plane (projector frame, metres)
    inlier_ratio: float
    rms_m: float
    kind: str = "free"  # floor | ceiling | wall (snapped with gravity) | free

    def ray_hit(self, origin: np.ndarray, dirs: np.ndarray) -> np.ndarray:
        denom = dirs @ self.normal
        lam = ((self.point - origin) @ self.normal) / denom
        return origin + dirs * lam[..., None]

    @property
    def axis_distance(self) -> float:
        """Distance from the projector lens to the plane along the optical axis."""
        z = self.ray_hit(np.zeros(3), np.array([[0.0, 0.0, 1.0]]))[0]
        return float(z[2])

    def to_dict(self) -> dict[str, Any]:
        return {"normal": self.normal.round(5).tolist(), "point": self.point.round(5).tolist(),
                "inlier_ratio": round(self.inlier_ratio, 4), "rms_mm": round(self.rms_m * 1000, 2),
                "axis_distance_m": round(self.axis_distance, 4), "kind": self.kind}


def undistort(px: np.ndarray, intr) -> np.ndarray:
    if not any(intr.dist):
        return px.astype(np.float64)
    pts = cv2.undistortPoints(px.reshape(-1, 1, 2).astype(np.float64), intr.K, np.array(intr.dist), P=intr.K)
    return pts.reshape(-1, 2)


def triangulate(procam: ProCam, cam_px: np.ndarray, proj_px: np.ndarray) -> np.ndarray:
    """Midpoint triangulation; returns (N, 3) points in the projector frame."""
    cam_px = undistort(cam_px, procam.camera)
    Kp_inv = np.linalg.inv(procam.projector.K)
    Kc_inv = np.linalg.inv(procam.camera.K)
    dp = (Kp_inv @ np.c_[proj_px, np.ones(len(proj_px))].T).T
    dc = (procam.R.T @ (Kc_inv @ np.c_[cam_px, np.ones(len(cam_px))].T)).T
    dp /= np.linalg.norm(dp, axis=1, keepdims=True)
    dc /= np.linalg.norm(dc, axis=1, keepdims=True)
    o1, o2 = np.zeros(3), procam.camera_center
    w0 = o1 - o2
    a = 1.0
    b = np.sum(dp * dc, axis=1)
    c = 1.0
    d = dp @ w0
    e = dc @ w0
    den = a * c - b * b
    den = np.where(np.abs(den) < 1e-12, 1e-12, den)
    s = (b * e - c * d) / den
    t = (a * e - b * d) / den
    return 0.5 * ((o1 + dp * s[:, None]) + (o2 + dc * t[:, None]))


def plane_normal_lsq(q: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Least-squares plane through points: (centroid, unit normal) via the 3x3 scatter matrix."""
    c = q.mean(axis=0)
    d = q - c
    w, v = np.linalg.eigh(d.T @ d)
    return c, v[:, 0]


def fit_plane(points: np.ndarray, rel_tol: float = 0.01, iters: int = 300, seed: int = 0) -> tuple[Plane, np.ndarray]:
    if len(points) < 20:
        raise ValueError("not enough points to fit a plane")
    rng = np.random.default_rng(seed)
    pts = points[np.isfinite(points).all(axis=1) & (points[:, 2] > 0.05)]
    sub = pts if len(pts) <= 4000 else pts[rng.choice(len(pts), 4000, replace=False)]
    tol = rel_tol * float(np.median(sub[:, 2]))
    best_inl, best = -1, None
    for _ in range(iters):
        a, b, c = sub[rng.choice(len(sub), 3, replace=False)]
        n = np.cross(b - a, c - a)
        nn = np.linalg.norm(n)
        if nn < 1e-9:
            continue
        n /= nn
        inl = int((np.abs((sub - a) @ n) < tol).sum())
        if inl > best_inl:
            best_inl, best = inl, (n, a)
    if best is None:
        raise ValueError("degenerate point cloud")
    n, a = best
    mask = np.abs((pts - a) @ n) < tol
    for _ in range(2):  # refine with SVD on inliers
        centroid, n = plane_normal_lsq(pts[mask])
        mask = np.abs((pts - centroid) @ n) < tol
    q = pts[mask]
    centroid, n = plane_normal_lsq(q)
    if n @ (-centroid) < 0:
        n = -n
    resid = (q - centroid) @ n
    full_mask = np.zeros(len(points), bool)
    full_mask[np.nonzero(np.isfinite(points).all(axis=1) & (points[:, 2] > 0.05))[0][mask]] = True
    return Plane(n, centroid, float(mask.mean()), float(np.sqrt(np.mean(resid ** 2)))), full_mask


@dataclass
class Keystone:
    homography: np.ndarray            # content px (W x H, y down) -> projector px
    rect_size_m: tuple[float, float]  # physical size on the surface
    corners_proj: np.ndarray          # (4, 2) projector px TL, TR, BR, BL
    up_source: str                    # gravity | projector
    coverage: float                   # rect area / usable area
    extra: dict[str, Any] = field(default_factory=dict)

    def css_matrix3d(self) -> str:
        H = self.homography / self.homography[2, 2]
        a, b, c = H[0]
        d, e, f = H[1]
        g, h, i = H[2]
        vals = [a, d, 0, g, b, e, 0, h, 0, 0, 1, 0, c, f, 0, i]
        return "matrix3d(" + ",".join(f"{v:.9g}" for v in vals) + ")"

    def to_dict(self) -> dict[str, Any]:
        return {"homography": (self.homography / self.homography[2, 2]).round(9).tolist(),
                "css": self.css_matrix3d(),
                "rect_size_m": [round(v, 4) for v in self.rect_size_m],
                "corners_proj": self.corners_proj.round(2).tolist(),
                "up_source": self.up_source, "coverage": round(self.coverage, 4)}


def signed_area(p: np.ndarray) -> float:
    """Shoelace area, positive for counter-clockwise in a y-up frame."""
    x, y = p[:, 0], p[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _halfplanes(poly: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Convex CCW polygon -> (A, b) with A @ p <= b inside."""
    A, b = [], []
    for i in range(len(poly)):
        p, q = poly[i], poly[(i + 1) % len(poly)]
        e = q - p
        nrm = np.array([e[1], -e[0]])  # outward for CCW
        A.append(nrm)
        b.append(nrm @ p)
    return np.array(A), np.array(b)


def largest_rect(poly: np.ndarray, aspect: float) -> tuple[np.ndarray, float]:
    """Largest axis-aligned rectangle of width/height = aspect inside a convex polygon.
    Returns (centre, half_height). Maximises min-of-affine functions by grid refinement."""
    hull = cv2.convexHull(poly.astype(np.float32)).reshape(-1, 2).astype(np.float64)
    if signed_area(hull) < 0:
        hull = hull[::-1]
    A, b = _halfplanes(hull)
    dirs = np.array([[-aspect, -1], [aspect, -1], [aspect, 1], [-aspect, 1]], dtype=np.float64)
    gain = np.max(A @ dirs.T, axis=1)  # worst corner per edge, per unit half-height

    def s_of(c):  # c: (M, 2)
        slack = b[None, :] - c @ A.T
        return np.min(slack / np.maximum(gain[None, :], 1e-12), axis=1)

    lo, hi = hull.min(axis=0), hull.max(axis=0)
    center, span = (lo + hi) / 2, (hi - lo) / 2
    best_c, best_s = center, -1.0
    for _ in range(12):
        gx = np.linspace(center[0] - span[0], center[0] + span[0], 21)
        gy = np.linspace(center[1] - span[1], center[1] + span[1], 21)
        C = np.stack(np.meshgrid(gx, gy), -1).reshape(-1, 2)
        s = s_of(C)
        k = int(np.argmax(s))
        if s[k] > best_s:
            best_s, best_c = float(s[k]), C[k]
        center, span = best_c, span * 0.35
    return best_c, max(best_s, 0.0)


def solve_keystone(procam: ProCam, plane: Plane, inlier_points: np.ndarray, up_proj: np.ndarray | None,
                   content_w: int = 1280, content_h: int = 800, margin: float = 0.03,
                   min_tilt: float = 0.35) -> Keystone:
    n = plane.normal
    up_source = "gravity"
    up = None
    if up_proj is not None:
        u = up_proj - (up_proj @ n) * n
        if np.linalg.norm(u) > min_tilt:
            up = u / np.linalg.norm(u)
    if up is None:  # surface is (nearly) horizontal: use the projector's own 'up' (-y)
        up_source = "projector"
        u = np.array([0.0, -1.0, 0.0])
        u = u - (u @ n) * n
        if np.linalg.norm(u) < 1e-3:
            u = np.array([0.0, 0.0, 1.0]) - n[2] * n
        up = u / np.linalg.norm(u)
    right = np.cross(-n, up)
    right /= np.linalg.norm(right)
    o = plane.point

    def to2(X):
        return np.stack([(X - o) @ right, (X - o) @ up], axis=-1)

    # usable region: decoded plane inliers, clipped to the projector frustum on the plane
    P = procam.projector
    Kp_inv = np.linalg.inv(P.K)
    corners_px = np.array([[0, 0], [P.width - 1, 0], [P.width - 1, P.height - 1], [0, P.height - 1]], float)
    rays = (Kp_inv @ np.c_[corners_px, np.ones(4)].T).T
    frustum2 = to2(plane.ray_hit(np.zeros(3), rays))
    region2 = to2(inlier_points)
    hull = cv2.convexHull(region2.astype(np.float32)).reshape(-1, 2).astype(np.float64)
    usable = _clip_convex(hull, frustum2)
    area_usable = abs(signed_area(usable)) if len(usable) >= 3 else 0.0
    if area_usable <= 0:
        raise ValueError("no usable projection area on the surface")
    aspect = content_w / content_h
    c, s = largest_rect(usable, aspect)
    s *= (1 - margin)
    rect2 = np.array([[c[0] - aspect * s, c[1] + s], [c[0] + aspect * s, c[1] + s],
                      [c[0] + aspect * s, c[1] - s], [c[0] - aspect * s, c[1] - s]])  # TL TR BR BL
    rect3 = o + rect2[:, :1] * right + rect2[:, 1:] * up
    proj = (P.K @ rect3.T).T
    corners_proj = proj[:, :2] / proj[:, 2:]
    src = np.array([[0, 0], [content_w, 0], [content_w, content_h], [0, content_h]], np.float64)
    H = cv2.getPerspectiveTransform(src.astype(np.float32), corners_proj.astype(np.float32)).astype(np.float64)
    cov = (4 * aspect * s * s) / area_usable if area_usable > 0 else 0.0
    return Keystone(H, (2 * aspect * s, 2 * s), corners_proj, up_source, cov,
                    {"usable_area_m2": round(area_usable, 5)})


def _clip_convex(subject: np.ndarray, clip: np.ndarray) -> np.ndarray:
    """Sutherland-Hodgman clip of convex polygons (both any orientation)."""
    def ccw(p):
        return p if signed_area(np.asarray(p)) > 0 else p[::-1]
    out = ccw(subject).tolist()
    clip = ccw(clip)
    for i in range(len(clip)):
        a, b = clip[i], clip[(i + 1) % len(clip)]
        inp, out = out, []
        if not inp:
            break
        def inside(p):
            return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) >= 0
        def inter(p, q):
            p, q = np.array(p), np.array(q)
            d1, d2 = q - p, b - a
            den = d1[0] * d2[1] - d1[1] * d2[0]
            t = ((a[0] - p[0]) * d2[1] - (a[1] - p[1]) * d2[0]) / den
            return (p + t * d1).tolist()
        for j in range(len(inp)):
            cur, prev = inp[j], inp[j - 1]
            if inside(cur):
                if not inside(prev):
                    out.append(inter(prev, cur))
                out.append(cur)
            elif inside(prev):
                out.append(inter(prev, cur))
    return np.array(out, dtype=np.float64)
