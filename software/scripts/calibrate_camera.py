#!/usr/bin/env python3
"""Calibrate the Lantern camera's intrinsics (focal length, principal point, lens distortion).

Print a chessboard (default 9x6 inner corners, 25 mm squares), then on the Pi:

    .venv/bin/python scripts/calibrate_camera.py --capture 20      # hold the board at varied angles
    .venv/bin/python scripts/calibrate_camera.py --images 'calib/*.jpg' --write config/lantern.yaml

The result goes into ``vision.camera.intrinsics``. The projector<->camera rotation and the
throw ratio are then refined automatically from ordinary scans (vision self-calibration).
"""

from __future__ import annotations

import argparse
import glob
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))


def capture(n: int, out: Path, width: int, height: int) -> None:
    from lantern.vision.camera import Picamera2Camera
    import asyncio

    cam = Picamera2Camera(width, height)
    out.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        print(f"[{i + 1}/{n}] hold the board still...", flush=True)
        time.sleep(2.0)
        frame = asyncio.run(cam.capture())
        cv2.imwrite(str(out / f"calib-{i:02d}.jpg"), frame)
    cam.close()


def calibrate(paths: list[str], cols: int, rows: int, square_mm: float):
    objp = np.zeros((rows * cols, 3), np.float32)
    objp[:, :2] = np.mgrid[0:cols, 0:rows].T.reshape(-1, 2) * square_mm / 1000
    obj, img, size = [], [], None
    for p in paths:
        g = cv2.imread(p, cv2.IMREAD_GRAYSCALE)
        size = g.shape[::-1]
        ok, corners = cv2.findChessboardCorners(g, (cols, rows))
        if not ok:
            print("  no board:", p)
            continue
        corners = cv2.cornerSubPix(g, corners, (11, 11), (-1, -1),
                                   (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 1e-3))
        obj.append(objp)
        img.append(corners)
    if len(obj) < 8:
        raise SystemExit(f"only {len(obj)} usable images; need at least 8")
    rms, K, dist, _, _ = cv2.calibrateCamera(obj, img, size, None, None)
    return rms, K, dist.ravel()[:5], size


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--capture", type=int, help="capture N images from the Pi camera into --dir")
    ap.add_argument("--dir", default="calib")
    ap.add_argument("--images", help="glob of images to calibrate from")
    ap.add_argument("--cols", type=int, default=9)
    ap.add_argument("--rows", type=int, default=6)
    ap.add_argument("--square-mm", type=float, default=25.0)
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=720)
    ap.add_argument("--write", help="config/lantern.yaml to update")
    a = ap.parse_args()
    if a.capture:
        capture(a.capture, Path(a.dir), a.width, a.height)
    paths = sorted(glob.glob(a.images or f"{a.dir}/*.jpg"))
    rms, K, dist, size = calibrate(paths, a.cols, a.rows, a.square_mm)
    intr = {"width": size[0], "height": size[1], "fx": float(K[0, 0]), "fy": float(K[1, 1]),
            "cx": float(K[0, 2]), "cy": float(K[1, 2]), "dist": [float(v) for v in dist]}
    print(f"reprojection RMS {rms:.3f} px")
    print(yaml.safe_dump({"intrinsics": intr}, sort_keys=False))
    if rms > 1.0:
        print("warning: RMS above 1 px - recapture with sharper, better-spread images")
    if a.write:
        p = Path(a.write)
        data = yaml.safe_load(p.read_text()) if p.exists() else {}
        data = data or {}
        data.setdefault("vision", {}).setdefault("camera", {})["intrinsics"] = intr
        p.write_text(yaml.safe_dump(data, sort_keys=False))
        print("written to", p)


if __name__ == "__main__":
    main()
