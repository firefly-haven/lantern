from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml

DEFAULT_CONFIG: dict[str, Any] = {
    "surfaces": {
        "desk": {"channel": "clock", "gravity_vector": None},
        "wall": {"channel": "status", "gravity_vector": None},
        "ceiling": {"channel": "clock", "gravity_vector": None},
    },
    "display": {"width": 1280, "height": 800, "fade_ms": 250},
    # auto: drive MOVING/settle from the IMU gyro (enable after measuring thresholds on the arm)
    "motion": {"gyro_threshold": 0.35, "settle_ms": 400, "auto": False, "gyro_threshold_dps": 20.0, "still_ms": 300},
    "pose": {"confidence_threshold": 0.90, "sample_window_ms": 500, "hysteresis": 0.03},
}


def _plain(value: Any) -> Any:
    """Convert numpy scalars/arrays (from the vision code) into YAML-safe builtins."""
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if hasattr(value, "dtype") and hasattr(value, "tolist"):
        return _plain(value.tolist())
    return value


class ConfigStore:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.data = self._load()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return deepcopy(DEFAULT_CONFIG)
        loaded = yaml.safe_load(self.path.read_text(encoding="utf-8")) or {}
        merged = deepcopy(DEFAULT_CONFIG)
        for section, values in loaded.items():
            if isinstance(values, dict) and isinstance(merged.get(section), dict):
                merged[section].update(values)
            else:
                merged[section] = values
        return merged

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(yaml.safe_dump(_plain(self.data), sort_keys=False), encoding="utf-8")

    def set_channel(self, surface: str, channel: str) -> None:
        if surface not in self.data["surfaces"]:
            raise KeyError(surface)
        self.data["surfaces"][surface]["channel"] = channel
        self.save()
