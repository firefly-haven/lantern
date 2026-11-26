import copy

import numpy as np
import pytest

from lantern.config import ConfigStore
from lantern.vision import sim
from lantern.vision.service import VisionService


@pytest.fixture(scope="session")
def truth_rig():
    return sim.default_rig()


@pytest.fixture
def make_world(truth_rig):
    def _make(surface=None, pose=None, **kw):
        return sim.SimWorld(truth_rig, surface or sim.wall(1.6), pose or sim.Pose(), **kw)
    return _make


@pytest.fixture
def make_service(tmp_path):
    def _make(world, procam=None, servo=True, name="lantern", gravity=True, **cfg):
        store = ConfigStore(tmp_path / f"{name}.yaml")
        store.data.setdefault("vision", {}).update(cfg)
        sv = sim.SimServo(world) if servo else sim.Servo()
        svc = VisionService(store, sim.SimCamera(world), sim.SimProjector(world), sv,
                            world.accel_g if gravity else (lambda: None),
                            store_dir=tmp_path / f"{name}-surfaces", procam=procam or copy.deepcopy(world.procam))
        return svc
    return _make


def true_projector_px(world, cam_px):
    """Ground truth: which projector pixel lights each camera pixel."""
    pc = world.procam
    d = (pc.R.T @ (np.linalg.inv(pc.camera.K) @ np.c_[cam_px, np.ones(len(cam_px))].T)).T
    C = pc.camera_center
    p0, n = world.plane_proj()
    lam = ((p0 - C) @ n) / (d @ n)
    X = C + d * lam[:, None]
    x = (pc.projector.K @ X.T).T
    return x[:, :2] / x[:, 2:]


def rect_on_true_plane(world, homography, w=1280, h=800):
    c = np.array([[0, 0, 1], [w, 0, 1], [w, h, 1], [0, h, 1.0]]).T
    q = homography @ c
    q = (q[:2] / q[2]).T
    rays = (np.linalg.inv(world.procam.projector.K) @ np.c_[q, np.ones(4)].T).T
    p0, n = world.plane_proj()
    X = rays * ((p0 @ n) / (rays @ n))[:, None]
    return q, X


def rect_metrics(X):
    e = [X[(i + 1) % 4] - X[i] for i in range(4)]
    angles = [np.degrees(np.arccos(abs(e[i] @ e[(i + 1) % 4]) / np.linalg.norm(e[i]) / np.linalg.norm(e[(i + 1) % 4])))
              for i in range(4)]
    return angles, np.linalg.norm(e[0]) / np.linalg.norm(e[1])
