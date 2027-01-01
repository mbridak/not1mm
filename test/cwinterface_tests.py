"""CW interface construction from radio configuration entries."""

import pytest

from not1mm.lib.cwinterface import CW


def test_cw_init_rejects_disabled_or_unknown_type():
    with pytest.raises(ValueError):
        CW({"cw_type": "none"})
    with pytest.raises(ValueError):
        CW({"cw_type": "unknown"})


def test_cw_init_creates_configured_keyer():
    cw = CW(
        {
            "cw_type": "cwdaemon",
            "cw_host": "cw.local",
            "cw_port": 7000,
        },
        speed=27,
    )
    assert cw.servertype == 1
    assert cw.host == "cw.local"
    assert cw.port == 7000
    assert cw.speed == 27
    assert (
        CW({"cw_type": "cat", "cw_host": "localhost", "cw_port": 6789}).servertype == 3
    )


def test_cw_init_winkeyer_sets_speed(monkeypatch):
    calls = []
    monkeypatch.setattr(
        CW,
        "set_winkeyer_speed",
        lambda self, speed: calls.append((self.servertype, speed)),
    )
    cw = CW(
        {
            "cw_type": "winkeyer",
            "cw_host": "localhost",
            "cw_port": 8000,
        },
        speed=32,
    )
    assert cw.servertype == 2
    assert cw.speed == 32
    assert calls == [(2, 32)]


def test_cw_init_winkeyer_serial_send_speed_stop_close(monkeypatch):
    writes = []

    class FakeSerial:
        def __init__(self, *args, **kwargs):
            self.is_open = True
            self.in_waiting = 0
            self.dtr = False
            self.rts = True

        def write(self, data):
            writes.append(bytes(data))
            return len(data)

        def read(self, n):
            return b""

        def close(self):
            self.is_open = False

    monkeypatch.setattr("not1mm.lib.cwinterface.serial.Serial", FakeSerial)
    cw = CW(
        {
            "cw_type": "winkeyer_serial",
            "cw_serial_port": "/dev/ttyUSB9",
        },
        speed=24,
    )
    assert cw.servertype == 4
    assert cw.serial_port == "/dev/ttyUSB9"
    assert cw._serial is not None
    assert cw._serial.dtr is True
    assert cw._serial.rts is False

    cw._serial_ready = True
    cw.sendcw("cq de ve2sg")
    cw.set_winkeyer_speed(28)
    cw.winkeyer_stop()
    cw.close()

    assert writes == [
        b"CQ DE VE2SG",
        bytes([0x02, 28]),
        b"\x0a",
        b"\x00\x03",
    ]
    assert cw._serial is None


def test_cw_winkeyer_serial_mode_register(monkeypatch):
    class FakeSerial:
        def __init__(self, *args, **kwargs):
            self.is_open = True

        def close(self):
            self.is_open = False

    monkeypatch.setattr("not1mm.lib.cwinterface.serial.Serial", FakeSerial)
    cw_b = CW({"cw_type": "winkeyer_serial", "cw_key_mode": "Iambic B"})
    assert cw_b._build_mode_register() == 0b11000100

    cw_a = CW(
        {
            "cw_type": "winkeyer_serial",
            "cw_key_mode": "Iambic A",
            "cw_key_out": "Key Out 2",
            "cw_paddle_swap": True,
            "cw_auto_space": True,
            "cw_ct_spacing": True,
        }
    )
    assert cw_a._build_mode_register() == 0b11011111
    assert cw_b._build_pin_config() == 0x07
    assert cw_a._build_pin_config() == 0x0B
    assert CW({"cw_type": "winkeyer_serial", "cw_key_out": "Both"})._build_pin_config() == 0x0F
