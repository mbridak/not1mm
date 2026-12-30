"""The radio-independent VFO state model and legacy mapping facade."""

import pytest

from not1mm.lib.ham_utility import get_logged_band, getband
from not1mm.lib.vfo import Vfo, VfoDescriptor


def _record(vfo):
    events = []

    def remember(name):
        def callback(value):
            events.append(
                (
                    name,
                    value,
                    vfo.freq,
                    vfo.mode,
                    vfo.bw,
                    vfo.is_online,
                    vfo.band,
                    vfo.logged_band,
                )
            )

        return callback

    vfo.freq_change.connect(remember("freq"))
    vfo.band_change.connect(remember("band"))
    vfo.mode_change.connect(remember("mode"))
    vfo.bw_change.connect(remember("bw"))
    vfo.online.connect(remember("online"))
    return events


def test_vfo_descriptor_capabilities_default_to_conservative():
    descriptor = VfoDescriptor("a", "VFO A")
    assert descriptor.id == "a"
    assert descriptor.label == "VFO A"
    assert descriptor.can_read_inactive is False
    assert descriptor.can_write_inactive is False
    assert descriptor.can_select is True


def test_vfo_needs_identity_and_defaults_label_to_id():
    with pytest.raises(ValueError):
        Vfo("")
    vfo = Vfo("b")
    assert vfo.id == "b"
    assert vfo.label == "b"
    assert vfo.freq == 0
    assert vfo.mode == ""
    assert vfo.bw == 0
    assert vfo.band == ""
    assert vfo.logged_band == "0.0"
    assert vfo.is_online is False


def test_update_is_atomic_and_signals_observe_the_new_snapshot():
    vfo = Vfo("a", "VFO A")
    events = _record(vfo)
    vfo.update_state(freq="14030000", mode="CW", bw="500", online=True)
    assert [event[0] for event in events] == [
        "freq",
        "band",
        "mode",
        "bw",
        "online",
    ]
    assert [(event[1], event[2:]) for event in events] == [
        (14030000, (14030000, "CW", 500, True, "20m", "14.0")),
        ("20m", (14030000, "CW", 500, True, "20m", "14.0")),
        ("CW", (14030000, "CW", 500, True, "20m", "14.0")),
        (500, (14030000, "CW", 500, True, "20m", "14.0")),
        (True, (14030000, "CW", 500, True, "20m", "14.0")),
    ]
    assert vfo.band == getband("14030000") == "20m"
    assert vfo.logged_band == get_logged_band("14030000") == "14.0"


def test_unchanged_update_emits_nothing():
    vfo = Vfo("a")
    vfo.update_state(freq=14030000, mode="CW", bw=500, online=True)
    events = _record(vfo)
    vfo.update_state(freq="14030000", mode="CW", bw="500", online=True)
    assert events == []


def test_frequency_within_band_only_emits_frequency_change():
    vfo = Vfo("a")
    vfo.update_state(freq=14030000, mode="CW")
    events = _record(vfo)
    vfo.update_state(freq=14040000)
    assert [event[:3] for event in events] == [
        ("freq", 14040000, 14040000),
    ]
    assert vfo.band == "20m"
    assert vfo.logged_band == "14.0"


def test_crossing_a_band_boundary_updates_both_band_forms_before_signal():
    vfo = Vfo("a")
    vfo.update_state(freq=14030000)
    events = _record(vfo)
    vfo.update_state(freq=21074000)
    assert [event[0] for event in events] == ["freq", "band"]
    assert events[1][1] == "15m"
    assert events[1][2:] == (21074000, "", 0, False, "15m", "21.0")
    assert vfo.logged_band == get_logged_band("21074000") == "21.0"


def test_out_of_band_frequency_clears_both_band_forms():
    vfo = Vfo("a")
    vfo.update_state(freq=14030000)
    events = _record(vfo)
    vfo.update_state(freq=1000)
    assert [event[0] for event in events] == ["freq", "band"]
    assert vfo.band == ""
    assert vfo.logged_band == "0.0"


def test_invalid_update_does_not_partially_change_state():
    vfo = Vfo("a")
    vfo.update_state(freq=14030000, mode="CW", bw=500)
    events = _record(vfo)
    with pytest.raises(ValueError):
        vfo.update_state(freq=21074000, mode="USB", bw=-1)
    assert vfo.freq == 14030000
    assert vfo.mode == "CW"
    assert vfo.bw == 500
    assert events == []


def test_multiple_subscribers_all_receive_changes():
    vfo = Vfo("a")
    first = []
    second = []
    vfo.freq_change.connect(first.append)
    vfo.freq_change.connect(second.append)
    vfo.update_state(freq=7035000)
    assert first == [7035000]
    assert second == [7035000]


def test_legacy_facade_reads_and_writes_through_the_model():
    vfo = Vfo("a")
    events = _record(vfo)
    assert vfo.get("vfoa") == 0
    assert vfo.get("missing", "default") == "default"
    assert "logged_band" in vfo

    vfo["vfoa"] = 14030000
    vfo["mode"] = "CW"
    vfo["bw"] = "500"
    vfo["online"] = True

    assert vfo["freq"] == 14030000
    assert vfo["mode"] == "CW"
    assert vfo["bw"] == 500
    assert vfo["band"] == "20m"
    assert vfo["logged_band"] == "14.0"
    assert vfo["online"] is True
    assert [event[0] for event in events] == [
        "freq",
        "band",
        "mode",
        "bw",
        "online",
    ]


def test_legacy_facade_does_not_write_derived_bands():
    vfo = Vfo("a")
    vfo.update_state(freq=14030000)
    events = _record(vfo)
    vfo["band"] = "40m"
    vfo["logged_band"] = "7.0"
    assert vfo.band == "20m"
    assert vfo.logged_band == "14.0"
    assert events == []


def test_legacy_facade_rejects_unknown_keys():
    vfo = Vfo("a")
    with pytest.raises(KeyError):
        _ = vfo["unknown"]
    with pytest.raises(KeyError):
        vfo["unknown"] = 1
