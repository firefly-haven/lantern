# Architecture

Lantern is a local web application split into backend, frontend, hardware I/O, state, and deployment layers.

## Runtime flow

1. `software/backend/lantern/hardware/imu.py` polls an MPU-6050 over I²C and exposes the latest raw accelerometer and gyroscope sample.
2. `software/backend/lantern/runtime.py` owns projector state: idle, moving, settling, displaying, blanking, selected pose, and channel.
3. `software/backend/lantern/main.py` exposes HTTP APIs, a WebSocket endpoint, and the built frontend.
4. `software/frontend/src/App.svelte` maintains a WebSocket connection and selects the control or display route.
5. `/display` renders a black-safe projector view; `/control` exposes simulation, channel assignment, and hardware telemetry.
6. YAML configuration stores display dimensions, surface assignments, and future calibration values.

## Current boundary

The physical IMU is sampled, but its readings do not yet drive the runtime state machine. Motion and pose transitions currently enter through simulation endpoints. This separation is intentional: calibration, filtering, threshold selection, classification, hysteresis, and sensor-failure handling remain TODOs.

## Deployment

The prototype uses two system services:

- a FastAPI/Uvicorn backend that also serves the built frontend;
- a Cage/Chromium kiosk on the projector console.

Sanitized templates are in `software/systemd/`. They contain replacement tokens instead of the prototype's account name and installation paths.

## Trust boundary

The development script binds to `0.0.0.0`; the README's manual local command binds to `127.0.0.1`. Anyone deploying the control API to a LAN or overlay network must choose and document an appropriate authenticated access path. The application itself currently has no authentication layer.
