"""Gray-code structured light: pattern generation and decoding.

Each axis is quantised into ``2**bits`` stripes no narrower than ``min_stripe_px`` projector
pixels; every bit is projected together with its inverse so decoding is a per-pixel
comparison that is robust to surface albedo and ambient light.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

import numpy as np


@dataclass(frozen=True)
class PatternSpec:
    name: str
    kind: str  # white | black | gray | focus
    axis: str = ""
    bit: int = 0
    inverted: bool = False


def axis_bits(size: int, min_stripe_px: int) -> int:
    return max(1, int(math.floor(math.log2(size / min_stripe_px))))


def pattern_sequence(width: int, height: int, min_stripe_px: int = 8) -> list[PatternSpec]:
    seq = [PatternSpec("white", "white"), PatternSpec("black", "black")]
    for axis, size in (("x", width), ("y", height)):
        for bit in range(axis_bits(size, min_stripe_px)):
            for inv in (False, True):
                seq.append(PatternSpec(f"gray-{axis}-{bit}-{'i' if inv else 'p'}", "gray", axis, bit, inv))
    return seq


def _gray_bit_row(size: int, bits: int, bit: int) -> np.ndarray:
    q = (np.arange(size) * (1 << bits)) // size
    g = q ^ (q >> 1)
    return ((g >> (bits - 1 - bit)) & 1).astype(np.uint8)


@lru_cache(maxsize=128)
def render_pattern(name: str, width: int, height: int, min_stripe_px: int = 8) -> np.ndarray:
    """Return the uint8 (height, width) image for a named pattern."""
    if name == "white":
        return np.full((height, width), 255, np.uint8)
    if name == "black":
        return np.zeros((height, width), np.uint8)
    if name == "focus":
        return focus_pattern(width, height)
    if name.startswith("gray-"):
        _, axis, bit, kind = name.split("-")
        bit = int(bit)
        size = width if axis == "x" else height
        bits = axis_bits(size, min_stripe_px)
        if not 0 <= bit < bits:
            raise KeyError(name)
        row = _gray_bit_row(size, bits, bit)
        if kind == "i":
            row = 1 - row
        img = np.broadcast_to(row[None, :] if axis == "x" else row[:, None], (height, width))
        return (img * 255).astype(np.uint8)
    raise KeyError(name)


def focus_pattern(width: int, height: int, cell: int = 4) -> np.ndarray:
    """Fine checkerboard with a mid-grey border: strong high-frequency content for sharpness."""
    yy, xx = np.mgrid[0:height, 0:width]
    img = (((xx // cell) + (yy // cell)) % 2 * 255).astype(np.uint8)
    return img


@dataclass
class Correspondences:
    cam: np.ndarray       # (N, 2) camera pixel centroids
    proj: np.ndarray      # (N, 2) projector pixel cell centres
    counts: np.ndarray    # (N,) camera pixels contributing to each cell
    valid_fraction: float  # fraction of camera pixels with a full valid code
    mask: np.ndarray      # (H, W) bool decoded-pixel mask


def decode(frames: dict[str, np.ndarray], width: int, height: int, min_stripe_px: int = 8,
           contrast_min: float = 0.06, bit_margin: float = 0.12, drop_bits: int = 0) -> Correspondences:
    """Decode captured frames (float32 0..1 or uint8, keyed by pattern name).

    ``drop_bits`` ignores the finest stripes (useful while the projector is still defocused)."""
    f = {k: (v.astype(np.float32) / 255.0 if v.dtype == np.uint8 else v.astype(np.float32)) for k, v in frames.items()}
    white, black = f["white"], f["black"]
    contrast = white - black
    valid = contrast > contrast_min
    codes = {}
    for axis, size in (("x", width), ("y", height)):
        bits = max(1, axis_bits(size, min_stripe_px) - drop_bits)
        g = np.zeros(white.shape, np.int32)
        for bit in range(bits):
            d = f[f"gray-{axis}-{bit}-p"] - f[f"gray-{axis}-{bit}-i"]
            valid &= np.abs(d) > bit_margin * np.maximum(contrast, 1e-6)
            g = (g << 1) | (d > 0)
        # gray -> binary
        b = g.copy()
        shift = g >> 1
        while shift.any():
            b ^= shift
            shift >>= 1
        codes[axis] = (b, bits)
    qx, bx = codes["x"]
    qy, by = codes["y"]
    h, w = white.shape
    vv, uu = np.nonzero(valid)
    cell = qy[vv, uu].astype(np.int64) * (1 << bx) + qx[vv, uu]
    ncell = (1 << bx) * (1 << by)
    cnt = np.bincount(cell, minlength=ncell)
    su = np.bincount(cell, weights=uu, minlength=ncell)
    sv = np.bincount(cell, weights=vv, minlength=ncell)
    present = np.nonzero(cnt)[0]
    if present.size == 0:
        return Correspondences(np.zeros((0, 2)), np.zeros((0, 2)), np.zeros(0), 0.0, valid)
    c = cnt[present]
    # reject partial cells at the edge of the decoded region and single-pixel outliers
    keep = c >= max(3, 0.5 * np.median(c))
    present, c = present[keep], c[keep]
    cam = np.stack([su[present] / c, sv[present] / c], axis=1)
    cx = (present % (1 << bx) + 0.5) * width / (1 << bx)
    cy = (present // (1 << bx) + 0.5) * height / (1 << by)
    proj = np.stack([cx, cy], axis=1) - 0.5  # pixel-centre convention
    return Correspondences(cam, proj, c.astype(np.float64), float(valid.mean()), valid)
