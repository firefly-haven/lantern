# Lantern

Lantern is a local-first projection-appliance prototype built around a Raspberry Pi 4, a Dell M110 projector, and an MPU-6050 inertial sensor. It provides a fullscreen projector view and a phone-friendly control UI. The intended behavior is to blank the projection while the lamp moves, then select a channel for a calibrated desk, wall, or ceiling pose after the device settles.

V0.2 adds a camera vision pipeline: after the head settles, Lantern recognizes the surface it is pointed at, squares the image up with structured-light keystone correction, and focuses with a servo. **V0.2 has so far been verified only in simulation**; see [V0.2 camera vision](#v02-camera-vision).

![Lantern calibration grid](assets/calibration-grid.png)

## Relationship to the original Lantern

This is an independent Linux/web implementation inspired by [Nord Projects' Android Things Lantern](https://github.com/nordprojects/lantern). Nord Projects' original used Android Things and Kotlin, an Android companion app, Nearby Connections, a laser projector, and its own mechanical design.

This repository instead uses Raspberry Pi OS, FastAPI/Python, Svelte/TypeScript, WebSockets, Cage, and Chromium. It does not contain the original project's Kotlin applications, companion app, or CAD files, and it is not an official Nord Projects project. The shared concept is a movable projector whose orientation selects surface-specific content.

The original project is Apache-2.0 licensed. This independent implementation is intentionally being prepared **without a license for now**; default copyright restrictions therefore apply. If reuse or contributions should be permitted later, add an explicit license then. Manually confirm that the attribution and independence statement above accurately describes how the code was developed before publication.

## Prototype status

**Implemented and locally tested/simulated**

- FastAPI state and health APIs
- Svelte projector and control routes
- WebSocket state updates
- immediate blanking and delayed simulated pose selection
- clock, status, and calibration channels
- persistent per-surface channel assignments
- MPU-6050 register decoding and live telemetry
- V0.2 camera vision (simulated camera/projector rig; 41 backend tests): Gray-code structured light, plane fit and keystone warp, ORB surface recognition, servo autofocus, and rig self-calibration
- opt-in gyro-threshold motion detection that fails safe to black on IMU loss (disabled by default; thresholds unmeasured)

**Tested on the prototype hardware**

- Raspberry Pi 4 running Raspberry Pi OS Lite
- Dell M110 at its detected 1280×800 mode
- Cage/Chromium fullscreen startup through systemd
- boot startup and backend restart after a forced failure
- MPU-6050 detection at I²C bus 1, address `0x68`, with live accelerometer and gyroscope telemetry

**Incomplete / TODO**

- running the V0.2 vision pipeline on the real camera, projector, and focus servo (exposure locking, display-to-capture latency)
- fitting the camera, servo, and focus linkage to the head
- calibrating physical desk, wall, and ceiling gravity vectors
- measuring gyro noise and arm vibration before enabling automatic motion detection
- IMU-driven pose/channel switching, measured confidence, and hysteresis
- proven fail-safe blanking for stale or failed sensor data
- complete cursor suppression on the projected output
- final arm/enclosure integration and long-duration reliability testing
- publishable CAD/mechanical drawings (none were found in the existing project)

## V0.2 camera vision

When the head settles, the camera decides what it is looking at and the projector squares itself up:

1. **Identify:** with the projector black, take an ambient frame. ORB features plus RANSAC are matched against the enrolled surfaces, gated by the IMU gravity vector. Featureless walls fall back to gravity plus the measured plane distance and orientation.
2. **Reuse:** if it is a known surface and the view has moved less than `reuse_calibration_px`, apply the stored keystone and focus immediately. Nothing flashes.
3. **Scan:** otherwise project 28 Gray-code frames (with inverses) and decode projector↔camera correspondences. Triangulate, fit the plane with RANSAC, snap it to horizontal or vertical using gravity, and solve the largest upright 16:10 rectangle on the lit part of that plane. The result is a homography that the display applies as a CSS `matrix3d`.
4. **Focus:** project a fine checkerboard and sweep an SG90 servo coarse-to-fine (parabolic peak, always approaching from below to absorb backlash). A learned distance→angle table seeds later searches.
5. **Unknown surface:** stay black. The control UI offers **Save surface**, which reuses the scan just taken.

Moving at any point aborts the pipeline and clears the projected pattern immediately. The display page shows patterns as a full-screen overlay and acknowledges each one over the WebSocket once it has been painted; the backend captures a frame only after that acknowledgement.

**Rig self-calibration.** The camera sits only ~41 mm from the projector lens, so triangulated orientation is very sensitive to rig error: in simulation, a 1 % focal error tilts the measured wall by about 20°. Every wall, desk, or ceiling scan is kept as a known-normal constraint. After five scans at varied tilts, a Levenberg–Marquardt fit recovers the camera rotation, focal lengths, and principal point; it reruns after every three new scans or on demand. In simulation, seven ordinary scans take wall-orientation error from 16° to 0.3°. Run `software/scripts/calibrate_camera.py` (chessboard) first for lens distortion.

### Simulation results

Backend suite: `cd software && uv run pytest -q` — 41 tests.

- Gray-code decode: median error under 1 px against ground truth; survives ~11 px defocus at full resolution and ~26 px by dropping the finest bits.
- Plane: under 1° normal error and under 2 % distance error on walls, desks, and ceilings with the rig calibrated.
- Keystone: corners within 1° of 90°, aspect 1.6 ± 1 %, wall "up" within 1° of gravity; the rectangle stays on a wall that ends mid-throw.
- Recognition: correct under dimmer light and a re-aimed head; unknown surfaces rejected; identical textures at different orientations separated by gravity; plain walls matched by geometry.
- Autofocus: within 1° of the optimum, including with 2° of servo backlash.
- Self-calibration: a miscalibrated rig (≈0.4° rotation, 1 % focal error, 1.5 mm position error) corrected from six scans to under 1° wall error.
- API: settle → unknown → enrol → displaying with warp; movement mid-scan aborts and blanks. Also run end to end against the real browser `/display` page with a simulated camera.

Single-core CPU time per settle on an Arm Cortex-A78AE at 1280×720: decode 143 ms, geometry 68 ms, ORB 39 ms, matching 8 surfaces 119 ms, sharpness 6 ms per frame. Expect roughly 2–3× that on a Raspberry Pi 4.

**Not yet hardware-tested:** everything in this section on the real camera, projector, and servo.

### Raspberry Pi camera and servo setup

```bash
sudo apt install -y python3-picamera2
cd software
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -e .
echo 'dtoverlay=pwm,pin=18,func=2' | sudo tee -a /boot/firmware/config.txt
sudo reboot
```

Then enable the camera and servo in `software/config/lantern.yaml` (see the commented `vision` block in `lantern.example.yaml`). Wiring is in [`hardware/wiring.md`](hardware/wiring.md). Without a camera, vision reports *not ready* and the head stays black after settling; the simulated-pose path is unchanged. For development, `vision.camera.driver: sim-display` drives the real `/display` page with a simulated camera looking at a simulated wall.

## Repository layout

- `software/` — backend, frontend, tests, dependency locks, scripts, and service templates
  - `software/backend/lantern/vision/` — camera, structured light, geometry, recognition, autofocus, self-calibration, and simulator (V0.2)
  - `software/backend/lantern/hardware/servo.py` — SG90 focus servo on kernel PWM
- `hardware/` — verified wiring and prototype BOM; CAD is currently a TODO
- `docs/` — architecture, setup, development notes, and publication checklist
- `assets/` — safe screenshots captured from the prototype UI

## Run locally

Requirements: Python 3.11 or newer, [`uv`](https://docs.astral.sh/uv/), Node.js 22.12 or newer (required by the current Vitest dev dependency), and npm.

```bash
cd software
cp config/lantern.example.yaml config/lantern.yaml
uv sync --dev
npm --prefix frontend ci
npm --prefix frontend run build
uv run uvicorn lantern.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Open:

- projector UI: <http://127.0.0.1:8000/display>
- control UI: <http://127.0.0.1:8000/control>
- health endpoint: <http://127.0.0.1:8000/api/health>

See [`docs/setup.md`](docs/setup.md) for Raspberry Pi and I²C prerequisites and [`docs/development.md`](docs/development.md) for verification commands.

## Safety

Power the Raspberry Pi off before changing I²C wiring. The included thresholds are prototype defaults, not calibrated values. Until sensor-driven failure behavior is implemented and tested, do not assume that a running process guarantees a safely blanked projection.
