# Prototype bill of materials

| Item | Verified model/details | Quantity | Notes |
| --- | --- | ---: | --- |
| Single-board computer | Raspberry Pi 4 | 1 | 64-bit Raspberry Pi OS Lite was used. RAM/storage variant is TODO. |
| Projector | Dell M110 | 1 | Detected and tested at 1280×800 over HDMI. |
| Inertial sensor | MPU-6050 breakout | 1 | I²C bus 1, address `0x68`, powered from 3.3 V. Exact breakout vendor is TODO. |
| Camera | Raspberry Pi CSI camera (Picamera2) | 1 | V0.2 vision; mounted ~41 mm from the projector lens. Exact module is TODO. Not yet hardware-tested. |
| Focus servo | SG90 micro servo | 1 | V0.2 autofocus via kernel PWM on GPIO18. Focus linkage not yet built. |
| HDMI cable/adapter | TODO | 1 | Exact cable and connector arrangement were not documented. |
| I²C hookup wire/connectors | TODO | as needed | Keep wiring short and away from projector power/HDMI where practical. |
| Raspberry Pi power supply | TODO | 1 | Record the tested supply rating before publication. |
| Projector power supply | TODO | 1 | Record the tested supply/model before publication. |
| Arm, mounts, and enclosure | TODO | as needed | No publishable CAD or dimensions were found. |
