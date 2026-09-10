import struct
import sys
from types import SimpleNamespace

import pytest

from lantern.hardware.imu import Mpu6050, decode_mpu6050_sample


def test_decode_mpu6050_sample_scales_sensor_registers():
    raw = struct.pack(">7h", 16384, -8192, 4096, 0, 131, -262, 0)

    sample = decode_mpu6050_sample(raw)

    assert sample["accel_g"] == {"x": 1.0, "y": -0.5, "z": 0.25}
    assert sample["gyro_dps"] == {"x": 1.0, "y": -2.0, "z": 0.0}


def test_mpu6050_closes_bus_when_identity_read_fails(monkeypatch):
    class FailingBus:
        instances = []

        def __init__(self, _bus_number):
            self.closed = False
            self.instances.append(self)

        def read_byte_data(self, _address, _register):
            raise OSError(121, "Remote I/O error")

        def close(self):
            self.closed = True

    fake_smbus2 = SimpleNamespace(SMBus=FailingBus, i2c_msg=object())
    monkeypatch.setitem(sys.modules, "smbus2", fake_smbus2)

    with pytest.raises(OSError, match="Remote I/O error"):
        Mpu6050()

    assert FailingBus.instances[0].closed is True
