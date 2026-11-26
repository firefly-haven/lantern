# MPU-6050 wiring

Power the Raspberry Pi off before connecting or changing the sensor wiring.

| MPU-6050 | Raspberry Pi 4 |
| --- | --- |
| `VCC` | 3.3 V, physical pin 1 or 17 |
| `GND` | Ground, physical pin 6 |
| `SDA` | GPIO2/SDA1, physical pin 3 |
| `SCL` | GPIO3/SCL1, physical pin 5 |
| `AD0` | Ground for address `0x68` |
| `INT` | Disconnected for the current polling implementation |

The prototype was verified with the sensor visible on `/dev/i2c-1` at `0x68`, and register `0x75` returned `0x68`. Exact breakout-board pin labels and onboard voltage regulation can vary; check the board documentation before wiring it.

# SG90 focus servo (V0.2, not yet hardware-tested)

| SG90 | Connection |
| --- | --- |
| Signal | GPIO18 / PWM0, physical pin 12 (`dtoverlay=pwm,pin=18,func=2`) |
| `V+` | 5 V supply |
| `GND` | Supply ground, common with Raspberry Pi ground |

The camera connects to the Raspberry Pi CSI connector and is read through Picamera2.
