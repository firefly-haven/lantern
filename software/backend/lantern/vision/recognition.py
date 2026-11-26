"""Surface recognition: ORB features + RANSAC homography, gated by gravity and plane geometry."""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np


def normalise(gray: np.ndarray) -> np.ndarray:
    if gray.dtype != np.uint8:
        gray = np.clip(gray * 255.0, 0, 255).astype(np.uint8)
    return cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)


@dataclass
class Features:
    pts: np.ndarray    # (N, 2) float32
    desc: np.ndarray   # (N, 32) uint8
    shape: tuple[int, int]

    @classmethod
    def extract(cls, gray: np.ndarray, nfeatures: int = 1500) -> "Features":
        img = normalise(gray)
        orb = cv2.ORB_create(nfeatures=nfeatures, scaleFactor=1.2, nlevels=8, fastThreshold=10)
        kps, desc = orb.detectAndCompute(img, None)
        if desc is None or not kps:
            return cls(np.zeros((0, 2), np.float32), np.zeros((0, 32), np.uint8), img.shape)
        return cls(np.array([k.pt for k in kps], np.float32), desc, img.shape)


@dataclass
class SurfaceSignature:
    name: str
    features: Features
    gravity: np.ndarray | None = None        # IMU-frame unit vector at enrolment
    plane_normal: np.ndarray | None = None   # projector frame
    distance_m: float | None = None
    calib_features: Features | None = None   # view at the time of the stored calibration

    def save(self) -> bytes:
        buf = io.BytesIO()
        cf = self.calib_features or self.features
        np.savez_compressed(
            buf, pts=self.features.pts, desc=self.features.desc, shape=np.array(self.features.shape),
            gravity=self.gravity if self.gravity is not None else np.zeros(0),
            plane_normal=self.plane_normal if self.plane_normal is not None else np.zeros(0),
            distance=np.array([self.distance_m if self.distance_m is not None else np.nan]),
            cpts=cf.pts, cdesc=cf.desc)
        return buf.getvalue()

    @classmethod
    def load(cls, name: str, data: bytes) -> "SurfaceSignature":
        z = np.load(io.BytesIO(data))
        shape = tuple(int(v) for v in z["shape"])
        g = z["gravity"] if z["gravity"].size else None
        n = z["plane_normal"] if z["plane_normal"].size else None
        d = float(z["distance"][0])
        return cls(name, Features(z["pts"], z["desc"], shape), g, n, None if np.isnan(d) else d,
                   Features(z["cpts"], z["cdesc"], shape))


@dataclass
class MatchResult:
    name: str | None
    confidence: float
    method: str  # features | geometry | none
    inliers: int = 0
    view_shift_px: float | None = None  # how far the view moved since the stored calibration
    scores: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "confidence": round(self.confidence, 3), "method": self.method,
                "inliers": self.inliers,
                "view_shift_px": None if self.view_shift_px is None else round(self.view_shift_px, 2),
                "scores": self.scores}


def match_features(a: Features, b: Features, ratio: float = 0.75) -> tuple[int, np.ndarray | None]:
    if len(a.desc) < 8 or len(b.desc) < 8:
        return 0, None
    bf = cv2.BFMatcher(cv2.NORM_HAMMING)
    knn = bf.knnMatch(a.desc, b.desc, k=2)
    good = [m for m, *rest in knn if rest and m.distance < ratio * rest[0].distance]
    if len(good) < 8:
        return len(good) // 4, None
    src = a.pts[[m.queryIdx for m in good]]
    dst = b.pts[[m.trainIdx for m in good]]
    H, mask = cv2.findHomography(src, dst, cv2.RANSAC, 5.0)
    if H is None:
        return 0, None
    return int(mask.sum()), H


def view_shift(H: np.ndarray, shape: tuple[int, int]) -> float:
    h, w = shape
    c = np.array([[0, 0], [w, 0], [w, h], [0, h]], np.float64)
    p = cv2.perspectiveTransform(c.reshape(-1, 1, 2), H).reshape(-1, 2)
    return float(np.max(np.linalg.norm(p - c, axis=1)))


def _angle_deg(a: np.ndarray, b: np.ndarray) -> float:
    c = float(np.clip(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)), -1, 1))
    return float(np.degrees(np.arccos(c)))


class Recogniser:
    def __init__(self, min_inliers: int = 25, ambiguity_ratio: float = 0.6, gravity_gate_deg: float = 25.0,
                 geometry_gravity_deg: float = 8.0, geometry_normal_deg: float = 10.0,
                 geometry_distance_rel: float = 0.10, geometry_confidence: float = 0.7):
        self.min_inliers = min_inliers
        self.ambiguity_ratio = ambiguity_ratio
        self.gravity_gate_deg = gravity_gate_deg
        self.geometry_gravity_deg = geometry_gravity_deg
        self.geometry_normal_deg = geometry_normal_deg
        self.geometry_distance_rel = geometry_distance_rel
        self.geometry_confidence = geometry_confidence

    def identify(self, library: list[SurfaceSignature], view: Features, gravity: np.ndarray | None,
                 plane_normal: np.ndarray | None = None, distance_m: float | None = None) -> MatchResult:
        if not library:
            return MatchResult(None, 0.0, "none")
        scored = []
        for sig in library:
            g_angle = _angle_deg(gravity, sig.gravity) if gravity is not None and sig.gravity is not None else None
            if g_angle is not None and g_angle > self.gravity_gate_deg:
                scored.append((sig, 0, None, g_angle))
                continue
            n_in, H = match_features(sig.features, view)
            scored.append((sig, n_in, H, g_angle))
        scored.sort(key=lambda s: -s[1])
        scores = {s[0].name: {"inliers": s[1], "gravity_deg": None if s[3] is None else round(s[3], 1)} for s in scored}
        best = scored[0]
        second = scored[1][1] if len(scored) > 1 else 0
        if best[1] >= self.min_inliers and second <= self.ambiguity_ratio * best[1]:
            conf = float(1 - np.exp(-best[1] / 40.0)) * (1 - 0.5 * second / max(best[1], 1))
            shift = None
            if best[0].calib_features is not None:
                n2, H2 = match_features(best[0].calib_features, view)
                if H2 is not None and n2 >= self.min_inliers:
                    shift = view_shift(H2, view.shape)
            return MatchResult(best[0].name, conf, "features", best[1], shift, scores)
        # featureless fallback: gravity + plane geometry must single out exactly one surface
        if gravity is not None and plane_normal is not None and distance_m is not None:
            cands = []
            for sig, _, _, g_angle in scored:
                if g_angle is None or sig.plane_normal is None or sig.distance_m is None:
                    continue
                if (g_angle <= self.geometry_gravity_deg
                        and _angle_deg(plane_normal, sig.plane_normal) <= self.geometry_normal_deg
                        and abs(distance_m - sig.distance_m) <= self.geometry_distance_rel * sig.distance_m):
                    cands.append(sig)
            if len(cands) == 1:
                return MatchResult(cands[0].name, self.geometry_confidence, "geometry", 0, None, scores)
        return MatchResult(None, 0.0, "none", best[1], None, scores)
