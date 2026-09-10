# Raspberry Pi setup

These notes describe the verified prototype shape. Package names and display behavior may vary by Raspberry Pi OS release.

## Hardware prerequisites

- Raspberry Pi 4 running 64-bit Raspberry Pi OS Lite
- HDMI projector; the prototype uses a Dell M110 at its detected 1280×800 mode
- MPU-6050 breakout powered at 3.3 V and wired as documented in [`../hardware/wiring.md`](../hardware/wiring.md)

Power the Pi off before changing wiring.

## Base packages

The prototype used Git, Python virtual environments/development headers, I²C tools, Avahi, curl, Cage, and Chromium. **TODO:** verify exact package names against the target OS image before treating this as an installer.

Enable I²C through `raspi-config`, reboot, and verify the interface and sensor before starting Lantern:

```bash
ls -l /dev/i2c-1
id -nG
i2cdetect -y 1
i2cget -y 1 0x68 0x75
```

Expected for the tested MPU-6050: address `0x68` appears and `WHO_AM_I` register `0x75` returns `0x68`.

## Application

Copy the repository to the Pi, then run:

```bash
cd software
cp config/lantern.example.yaml config/lantern.yaml
python3 -m venv .venv
.venv/bin/pip install -e .
npm --prefix frontend ci
npm --prefix frontend run build
.venv/bin/uvicorn lantern.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Verify:

```bash
curl -fsS http://127.0.0.1:8000/api/health
```

## Services

See `software/systemd/README.md`. The service files are templates and must be reviewed and rendered for the target account, paths, and user ID before installation.

## Display validation

Connect the projector before boot so KMS can read its EDID. Verify the detected connector and mode rather than forcing the prototype's resolution on different hardware. The included calibration channel renders a 1280×800 grid because that is the verified native mode of the Dell M110 prototype.
