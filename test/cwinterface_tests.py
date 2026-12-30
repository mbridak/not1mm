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
