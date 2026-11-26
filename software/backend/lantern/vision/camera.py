"""Camera adapters: Picamera2 (Arducam / Camera Module on the Pi CSI port) and OpenCV fallback."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import numpy as np


class CameraUnavailable(RuntimeError):
    pass


class Camera:
    """Interface. ``capture()`` returns a uint8 grayscale frame taken *after* the call started."""

    available = False
    width = 0
    height = 0

    async def capture(self) -> np.ndarray:
        raise CameraUnavailable("no camera")

    async def lock_exposure(self) -> None:
        """Freeze exposure/gain/white balance (structured light needs a fixed response)."""

    async def auto_exposure(self) -> None:
        """Return to automatic exposure (ambient recognition frames)."""

    def close(self) -> None:
        pass

    def snapshot(self) -> dict[str, Any]:
        return {"available": self.available, "driver": type(self).__name__, "size": [self.width, self.height]}


class Picamera2Camera(Camera):
    available = True

    def __init__(self, width: int = 1280, height: int = 720, discard: int = 1):
        try:
            from picamera2 import Picamera2  # type: ignore
        except ImportError as exc:  # apt: python3-picamera2 (venv needs --system-site-packages)
            raise CameraUnavailable("picamera2 is not installed") from exc
        try:
            self.cam = Picamera2()
        except Exception as exc:  # no sensor on the CSI port
            raise CameraUnavailable(str(exc)) from exc
        cfg = self.cam.create_video_configuration(main={"size": (width, height), "format": "YUV420"},
                                                  buffer_count=3)
        self.cam.configure(cfg)
        self.cam.start()
        self.width, self.height, self.discard = width, height, discard
        time.sleep(0.5)

    def _grab(self) -> np.ndarray:
        # The first request may already be in flight from before the pattern changed: discard it.
        for _ in range(self.discard):
            self.cam.capture_request().release()
        req = self.cam.capture_request()
        try:
            yuv = req.make_array("main")
        finally:
            req.release()
        return np.ascontiguousarray(yuv[: self.height, : self.width])  # Y plane = luminance

    async def capture(self) -> np.ndarray:
        return await asyncio.to_thread(self._grab)

    async def lock_exposure(self) -> None:
        def run():
            md = self.cam.capture_metadata()
            self.cam.set_controls({"AeEnable": False, "AwbEnable": False,
                                   "ExposureTime": int(md["ExposureTime"] * 0.8),
                                   "AnalogueGain": float(md["AnalogueGain"])})
            time.sleep(0.15)
        await asyncio.to_thread(run)

    async def auto_exposure(self) -> None:
        def run():
            self.cam.set_controls({"AeEnable": True, "AwbEnable": True})
            time.sleep(0.3)
        await asyncio.to_thread(run)

    def close(self) -> None:
        try:
            self.cam.stop()
            self.cam.close()
        except Exception:
            pass


class OpenCVCamera(Camera):
    available = True

    def __init__(self, index: int = 0, width: int = 1280, height: int = 720, discard: int = 2):
        import cv2
        self.cv2 = cv2
        self.cap = cv2.VideoCapture(index)
        if not self.cap.isOpened():
            raise CameraUnavailable(f"OpenCV camera {index} did not open")
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        self.width = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.height = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.discard = discard

    def _grab(self) -> np.ndarray:
        for _ in range(self.discard):
            self.cap.grab()
        ok, frame = self.cap.read()
        if not ok:
            raise CameraUnavailable("frame read failed")
        return self.cv2.cvtColor(frame, self.cv2.COLOR_BGR2GRAY)

    async def capture(self) -> np.ndarray:
        return await asyncio.to_thread(self._grab)

    async def lock_exposure(self) -> None:
        self.cap.set(self.cv2.CAP_PROP_AUTO_EXPOSURE, 1)

    async def auto_exposure(self) -> None:
        self.cap.set(self.cv2.CAP_PROP_AUTO_EXPOSURE, 3)

    def close(self) -> None:
        self.cap.release()


def open_camera(cfg: dict[str, Any] | None) -> tuple[Camera, str | None]:
    cfg = cfg or {}
    driver = cfg.get("driver", "auto")
    w, h = int(cfg.get("width", 1280)), int(cfg.get("height", 720))
    errors = []
    order = ["picamera2", "opencv"] if driver == "auto" else [driver]
    for d in order:
        try:
            if d == "picamera2":
                return Picamera2Camera(w, h), None
            if d == "opencv":
                return OpenCVCamera(int(cfg.get("index", 0)), w, h), None
            if d == "none":
                return Camera(), "camera disabled"
        except (CameraUnavailable, ImportError) as exc:
            errors.append(f"{d}: {exc}")
    return Camera(), "; ".join(errors) or "no camera"
