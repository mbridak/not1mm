"""MainWindow's selected-VFO binding and compatibility state view."""

import datetime
import time
from types import SimpleNamespace

import pytest
from PyQt6.QtWidgets import QApplication

from not1mm.__main__ import MainWindow
from not1mm.lib.cat_fake import FakeCAT
from not1mm.lib.version import __version__
from not1mm.radio import Radio


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance()
    return instance or QApplication([])


def wait_until(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QApplication.processEvents()
        if predicate():
            return
        time.sleep(0.005)
    raise AssertionError("condition was not reached before timeout")


class FakeButton:
    def __init__(self, checked=False):
        self.checked = checked

    def isChecked(self):
        return self.checked


class FakeBandmap:
    def __init__(self):
        self.messages = []

    def msg_from_main(self, command):
        self.messages.append(command)


class FakeServerIcon:
    def __init__(self):
        self.pixmaps = []

    def setPixmap(self, pixmap):
        self.pixmaps.append(pixmap)


class FakeLabel:
    def __init__(self):
        self.text = ""

    def setText(self, text):
        self.text = text


class MainHarness:
    """Small harness borrowing MainWindow's VFO integration methods."""

    radio_state = MainWindow.radio_state
    _vfo_memory_key = staticmethod(MainWindow._vfo_memory_key)

    def __init__(self, radio):
        self.rig_control = radio
        self.vfo = radio.vfos
        self.pref = {
            "band_memory": {},
            "sandpqsy": False,
            "run_to_sp_on_qsy": False,
            "useserver": False,
            "current_op": "",
            "run_state": False,
        }
        self.contact = {}
        self.current_mode = ""
        self.bandmap_window = FakeBandmap()
        self.server_icon = FakeServerIcon()
        self.vfo_label = FakeLabel()
        self.radioButton_sp = FakeButton()
        self.radioButton_run = FakeButton()
        self.n1mm = None
        self.auto_cq = False
        self.auto_cq_then = datetime.datetime.now(tz=datetime.UTC)
        self.auto_cq_time = self.auto_cq_then
        self.auto_cq_delay = 15000
        self.server_seen = datetime.datetime.now(tz=datetime.UTC) + datetime.timedelta(
            hours=1
        )
        self.sandpfreq = 0
        self.cq_freq = None
        self._bound_vfo = None
        self._active_vfo_band = None
        self.band_memory_key = {}
        self.clears = 0
        self.titles = 0
        self.indicators = []
        self.modes = []
        self.icons = []

    def clearinputs(self):
        self.clears += 1

    def setmode(self, mode):
        self.modes.append(mode)
        if mode in ("CW", "CW-U", "CW-L", "CWR"):
            self.current_mode = "CW"
        elif mode in ("FM", "NFM"):
            self.current_mode = "FM"
        elif mode in ("LSB", "USB", "SSB", "AM"):
            self.current_mode = "SSB"
        elif mode in (
            "RTTY",
            "RTTY-R",
            "LSB-D",
            "USB-D",
            "AM-D",
            "FM-D",
            "DIGI-U",
            "DIGI-L",
            "DIG",
            "RTTYR",
            "PKTLSB",
            "PKTUSB",
            "FSK",
            "PKT",
        ):
            self.current_mode = "RTTY"

    def set_band_indicator(self, band):
        self.indicators.append(band)

    def set_window_title(self):
        self.titles += 1

    def set_radio_icon(self, state):
        self.icons.append(state)

    def mark_multiplier_windows_dirty(self): ...


for _name in (
    "_radio_housekeeping",
    "_send_bandmap_state",
    "_update_radio_icon",
    "_unbind_active_vfo",
    "_bind_active_vfo",
    "_on_vfos_changed",
    "_on_active_vfo_changed",
    "_refresh_from_active_vfo",
    "_apply_vfo_mode",
    "_publish_active_vfo",
    "_on_active_vfo_freq_change",
    "_on_active_vfo_band_change",
    "_on_active_vfo_mode_change",
    "_on_active_vfo_bw_change",
    "_on_active_vfo_online",
    "_update_vfo_label",
    "_active_vfo",
    "_active_band_memory_key",
    "update_band_memory",
    "get_band_memory",
):
    setattr(MainHarness, _name, getattr(MainWindow, _name))


def _start_radio():
    radio = Radio("fake", "127.0.0.1", 0)
    radio.delta = 10
    harness = MainHarness(radio)
    radio.active_vfo_changed.connect(harness._on_active_vfo_changed)
    radio.vfos_changed.connect(harness._on_vfos_changed)
    radio.start()
    wait_until(
        lambda: radio.online
        and len(radio.vfos) == 2
        and radio.vfos[0].freq > 0
        and harness._bound_vfo is radio.vfos[0]
    )
    return radio, harness


def test_radio_state_fallback_is_stable_until_a_vfo_is_selected(app):
    radio = Radio("fake", "127.0.0.1", 0)
    harness = MainHarness(radio)
    first = harness.radio_state
    assert first is harness.radio_state
    first["vfoa"] = "14030000"
    first["mode"] = "CW"
    first["band"] = "ignored"
    assert harness.radio_state["freq"] == "14030000"
    assert harness.radio_state["band"] == "20m"
    assert harness.radio_state["logged_band"] == "14.0"
    assert harness.radio_state["mode"] == "CW"


def test_main_binds_only_selected_vfo_and_alias_follows_selection(app):
    radio, harness = _start_radio()
    try:
        a, b = radio.vfos
        harness.pref["sandpqsy"] = True
        harness.radioButton_sp.checked = True
        harness.sandpfreq = 14000000
        titles = harness.titles
        harness.clears = 0
        assert harness.vfo_label.text == "VFO A 14032.0 CW"

        radio.set_vfo("21074000", "B")
        wait_until(lambda: b.freq == 21074000)
        assert harness._bound_vfo is a
        assert harness.clears == 0
        assert harness.contact["Band"] == a.logged_band == "14.0"
        assert harness.radio_state is a
        assert harness.titles == titles

        radio.select_vfo("B")
        assert harness._bound_vfo is b
        assert harness.radio_state is b
        assert harness.radio_state["vfoa"] == 21074000
        assert harness.contact["Band"] == b.logged_band == "21.0"
        assert harness.indicators[-1] == "15m"
        assert harness.vfo_label.text == "VFO B 21074.0 LSB"
        assert harness.clears == 0
        assert titles + 1 == harness.titles
        assert "vfob" in harness.pref["band_memory"]
        assert "vfoa" in harness.pref["band_memory"]

        titles = harness.titles
        radio.set_vfo("21200000", b)
        wait_until(lambda: b.freq == 21200000)
        assert harness.clears == 1
        assert harness.titles == titles + 1
        assert harness.contact["Band"] == "21.0"
        assert harness.vfo_label.text == "VFO B 21200.0 LSB"

        harness._update_vfo_label(None)
        assert harness.vfo_label.text == ""
    finally:
        radio.stop()


def test_housekeeping_keeps_legacy_bandmap_state_updated(app):
    radio, harness = _start_radio()
    try:
        active = radio.vfos[0]
        harness.bandmap_window.messages.clear()
        harness._radio_housekeeping()
        assert harness.bandmap_window.messages == [
            {
                "cmd": "RADIO_STATE",
                "band": active.band,
                "vfoa": str(active.freq),
                "mode": active.mode,
                "bw": str(active.bw),
            }
        ]
    finally:
        radio.stop()


def test_online_change_updates_active_radio_icon(app):
    radio, harness = _start_radio()
    try:
        harness.icons.clear()
        radio.vfos[0].update_state(online=False)
        assert harness.icons[-1] == 0
        radio.interface = "rigctld"
        radio.vfos[0].update_state(online=True)
        assert harness.icons[-1] == 2
        radio.vfos[0].update_state(online=False)
        assert harness.icons[-1] == 1
        radio.vfos[0].update_state(online=True)
        assert harness.icons[-1] == 2
    finally:
        radio.stop()


def _title_main(contest="CQ WW", station="K1ABC", operator="K2DEF", weather="SFI 120"):
    main = SimpleNamespace(
        contest=SimpleNamespace(name=contest) if contest else None,
        station={"Call": station},
        pref={"current_op": operator},
        spaceweather=weather,
        title=None,
    )

    def setWindowTitle(title):
        main.title = title

    main.setWindowTitle = setWindowTitle
    return main


def test_window_title_has_contest_station_operator_weather_and_version():
    main = _title_main()
    MainWindow.set_window_title(main)
    assert main.title == f"CQ WW - K1ABC - Op: K2DEF - SFI 120 - Not1MM v{__version__}"


def test_window_title_omits_operator_when_it_matches_station_call():
    main = _title_main(operator="k1abc ")
    MainWindow.set_window_title(main)
    assert main.title == f"CQ WW - K1ABC - SFI 120 - Not1MM v{__version__}"


def test_window_title_avoids_empty_sections_and_double_separators():
    main = _title_main(weather="")
    MainWindow.set_window_title(main)
    assert main.title == f"CQ WW - K1ABC - Op: K2DEF - Not1MM v{__version__}"
    assert " -  - " not in main.title
    assert "--" not in main.title


def test_window_title_falls_back_to_program_when_other_fields_are_empty():
    main = _title_main(contest="", station="", operator="", weather="")
    MainWindow.set_window_title(main)
    assert main.title == f"Not1MM v{__version__}"
