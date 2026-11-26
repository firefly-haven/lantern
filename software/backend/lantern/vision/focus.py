"""Image sharpness and servo autofocus search."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Awaitable, Callable

import cv2
import numpy as np


def sharpness(gray: np.ndarray, mask: np.ndarray | None = None) -> float:
    """Brightness-normalised Tenengrad (mean squared Sobel gradient / mean^2)."""
    g = gray.astype(np.float32)
    if g.max() > 1.5:
        g /= 255.0
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
    e = gx * gx + gy * gy
    if mask is not None and mask.any():
        m = cv2.erode(mask.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
        if m.any():
            return float(e[m].mean() / max(float(g[m].mean()) ** 2, 1e-6))
    return float(e.mean() / max(float(g.mean()) ** 2, 1e-6))


@dataclass
class FocusResult:
    angle_deg: float
    score: float
    evaluations: int
    curve: list[tuple[float, float]] = field(default_factory=list)

    def to_dict(self):
        return {"angle_deg": round(self.angle_deg, 2), "score": round(self.score, 4), "evaluations": self.evaluations,
                "curve": [[round(a, 2), round(s, 4)] for a, s in self.curve]}


class FocusLUT:
    """Learned distance -> servo angle table (thin-lens focus is ~linear in 1/distance)."""

    def __init__(self, entries: list[list[float]] | None = None):
        self.entries = sorted([(float(d), float(a)) for d, a in (entries or [])])

    def predict(self, distance_m: float) -> float | None:
        if not self.entries:
            return None
        if len(self.entries) == 1:
            return self.entries[0][1]
        x = np.array([1 / d for d, _ in self.entries])
        y = np.array([a for _, a in self.entries])
        if len(self.entries) == 2 or np.ptp(x) < 1e-6:
            k = np.polyfit(x, y, 1) if np.ptp(x) > 1e-6 else (0.0, y.mean())
        else:
            k = np.polyfit(x, y, 1)
        return float(np.polyval(k, 1 / distance_m))

    def add(self, distance_m: float, angle_deg: float) -> None:
        self.entries = [(d, a) for d, a in self.entries if abs(d - distance_m) > 0.05 * distance_m]
        self.entries.append((distance_m, angle_deg))
        self.entries.sort()
        self.entries = self.entries[-24:]

    def to_list(self) -> list[list[float]]:
        return [[round(d, 4), round(a, 3)] for d, a in self.entries]


Move = Callable[[float], Awaitable[None]]
Score = Callable[[], Awaitable[float]]


async def autofocus(move: Move, score: Score, lo: float, hi: float, seed: float | None = None,
                    seed_span: float = 10.0, coarse_step: float = 8.0, fine_step: float = 1.5,
                    backlash_deg: float = 3.0) -> FocusResult:
    """Coarse-to-fine search. Every sweep approaches its positions from below (increasing
    angle) so linkage backlash is always taken up in the same direction; so does the final move."""
    curve: list[tuple[float, float]] = []

    async def sweep(a0: float, a1: float, step: float) -> list[tuple[float, float]]:
        a0, a1 = max(lo, a0), min(hi, a1)
        n = max(2, int(np.ceil((a1 - a0) / step)) + 1)
        await move(max(lo, a0 - backlash_deg))
        pts = []
        for a in np.linspace(a0, a1, n):
            await move(float(a))
            s = await score()
            pts.append((float(a), s))
            curve.append((float(a), s))
        return pts

    if seed is not None:
        seed = float(np.clip(seed, lo, hi))
        pts = await sweep(seed - seed_span, seed + seed_span, fine_step * 2)
        best = max(pts, key=lambda p: p[1])
        if best[0] in (pts[0][0], pts[-1][0]) and lo < best[0] < hi:
            pts = await sweep(lo, hi, coarse_step)  # seed was wrong: full coarse sweep
            best = max(pts, key=lambda p: p[1])
            span = coarse_step
        else:
            span = fine_step * 2
    else:
        pts = await sweep(lo, hi, coarse_step)
        best = max(pts, key=lambda p: p[1])
        span = coarse_step
    fine = await sweep(best[0] - span, best[0] + span, fine_step)
    k = int(np.argmax([v for _, v in fine]))
    angle = fine[k][0]
    if 0 < k < len(fine) - 1:  # parabolic peak interpolation
        (a0, s0), (a1, s1), (a2, s2) = fine[k - 1], fine[k], fine[k + 1]
        den = s0 - 2 * s1 + s2
        if den < 0:
            angle = a1 + 0.5 * (s0 - s2) / den * (a2 - a1)
    await move(max(lo, angle - backlash_deg))
    await move(float(angle))
    final = await score()
    curve.append((float(angle), final))
    return FocusResult(float(angle), final, len(curve), curve)
