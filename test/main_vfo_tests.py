"""MainWindow's selected-VFO binding and compatibility state view."""

import datetime
import time
from types import SimpleNamespace

import pytest
from PyQt6.QtWidgets import QApplication

from not1mm.__main__ import MainWindow
from not1mm.lib.cat_fake import FakeCAT
from not1mm.lib.preferences import default_radio_entry
from not1mm.lib.version import __version__
from not1mm.logentry import EntryView, LogEntry
from not1mm.radio import Radio


def _fake_radio():
    return Radio(
        {
            **default_radio_entry(),
            "cat": "none",
            "host": "127.0.0.1",
            "port": 0,
        }
    )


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
    _vfo_memory_key = MainWindow._vfo_memory_key

    def __init__(self, radio):
        self.rig_control = radio
        self.vfo = radio.vfos
        self.active_radio_key = None
        self._radio_signature = None
        self._cw_signature = None
        self.vfo_window = None
        self.cw = None
        self.cw_speed = SimpleNamespace(values=[], setValue=lambda v: None)
        self.voice_process = SimpleNamespace(sounddevice="default")
        self.pref = {
            "band_memory": {},
            "sandpqsy": False,
            "run_to_sp_on_qsy": False,
            "useserver": False,
            "current_op": "",
            "run_state": False,
            "cw_speed": 20,
            "radios": {"radio-1": default_radio_entry()},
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
        self.log_entry = LogEntry(self)
        self.log_entry.bind_view(EntryView(self))
        self.log_entry.clearinputs = self.clearinputs
        self.log_entry.set_band_indicator = self.set_band_indicator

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
    "_radio_display_name",
    "_active_vfo",
    "_active_band_memory_key",
    "_ensure_active_radio_key",
    "_active_radio_entry",
    "_radio_cw_type",
    "_radio_sound_output",
    "_stop_radio",
    "_start_radio",
    "_configure_cw",
    "_apply_sound_output",
    "_apply_active_radio",
    "select_active_radio",
    "select_active_vfo",
    "_build_log_entry_menu",
    "update_band_memory",
    "get_band_memory",
):
    setattr(MainHarness, _name, getattr(MainWindow, _name))


def _start_radio():
    radio = _fake_radio()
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
    radio = _fake_radio()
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
        harness.log_entry.sandpfreq = 14000000
        titles = harness.titles
        harness.clears = 0
        assert harness.vfo_label.text == "Radio 1 · VFO A · 14032.0 · CW"

        radio.set_vfo("21074000", "B")
        wait_until(lambda: b.freq == 21074000)
        assert harness._bound_vfo is a
        assert harness.clears == 0
        assert harness.log_entry.contact["Band"] == a.logged_band == "14.0"
        assert harness.radio_state is a
        assert harness.titles == titles

        radio.select_vfo("B")
        assert harness._bound_vfo is b
        assert harness.radio_state is b
        assert harness.radio_state["vfoa"] == 21074000
        assert harness.log_entry.contact["Band"] == b.logged_band == "21.0"
        assert harness.indicators[-1] == "15m"
        assert harness.vfo_label.text == "Radio 1 · VFO B · 21074.0 · LSB"
        assert harness.clears == 0
        assert titles + 1 == harness.titles
        assert "vfob" in harness.pref["band_memory"]
        assert "vfoa" in harness.pref["band_memory"]

        titles = harness.titles
        radio.set_vfo("21200000", b)
        wait_until(lambda: b.freq == 21200000)
        assert harness.clears == 1
        assert harness.titles == titles + 1
        assert harness.log_entry.contact["Band"] == "21.0"
        assert harness.vfo_label.text == "Radio 1 · VFO B · 21200.0 · LSB"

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


class FakeVfoWindow:
    def __init__(self):
        self.radios = []

    def set_radio(self, radio):
        self.radios.append(radio)


def _start_two_radio_harness():
    harness = MainHarness(_fake_radio())
    harness.pref["radios"] = {
        "radio-1": {
            **default_radio_entry("Main Rig"),
            "cat": "none",
            "sound_output": "Speakers",
            "cw_type": "cwdaemon",
        },
        "radio-2": {
            **default_radio_entry("Backup Rig"),
            "cat": "none",
            "sound_output": "Headphones",
            "cw_type": "none",
        },
    }
    harness.vfo_window = FakeVfoWindow()
    harness._apply_active_radio(force=True)
    wait_until(
        lambda: harness.rig_control is not None
        and harness.rig_control.online
        and len(harness.rig_control.vfos) == 2
        and harness._bound_vfo is harness.rig_control.vfos[0]
    )
    return harness


def test_switching_active_radio_rebinds_and_applies_per_radio_settings(app):
    harness = _start_two_radio_harness()
    try:
        first_radio = harness.rig_control
        assert harness.active_radio_key == "radio-1"
        assert harness._radio_cw_type() == "cwdaemon"
        assert harness.cw is not None and harness.cw.servertype == 1
        assert harness._radio_sound_output() == "Speakers"
        assert harness.voice_process.sounddevice == "Speakers"
        assert harness.vfo_window.radios == [first_radio]

        assert harness.select_active_radio("radio-2") is True
        second_radio = harness.rig_control
        assert second_radio is not first_radio
        assert first_radio._thread is None
        assert harness.active_radio_key == "radio-2"
        assert harness._radio_cw_type() == "none"
        assert harness.cw is None
        assert harness._radio_sound_output() == "Headphones"
        assert harness.voice_process.sounddevice == "Headphones"
        assert harness.vfo_window.radios[-1] is second_radio
        wait_until(
            lambda: second_radio.online
            and len(second_radio.vfos) == 2
            and harness._bound_vfo is second_radio.vfos[0]
        )
        assert harness.radio_state is second_radio.vfos[0]
        assert harness.vfo_label.text == "Backup Rig · VFO A · 14032.0 · CW"
        harness.pref["radios"]["radio-2"]["name"] = "Renamed Backup"
        harness._apply_active_radio()
        assert harness.vfo_label.text == "Renamed Backup · VFO A · 14032.0 · CW"
    finally:
        harness._stop_radio()


def test_band_memory_keys_are_radio_scoped_with_legacy_default(app):
    harness = _start_two_radio_harness()
    try:
        radio_vfos = harness.rig_control.vfos
        assert harness._vfo_memory_key(radio_vfos[0]) == "vfoa"
        assert harness._vfo_memory_key(radio_vfos[1]) == "vfob"

        harness.select_active_radio("radio-2")
        wait_until(
            lambda: harness.rig_control.online and len(harness.rig_control.vfos) == 2
        )
        second_vfos = harness.rig_control.vfos
        assert harness._vfo_memory_key(second_vfos[0]) == "radio-2:vfoa"
        assert harness._vfo_memory_key(second_vfos[1]) == "radio-2:vfob"
    finally:
        harness._stop_radio()


def test_active_radio_reconciles_only_when_active_entry_changes(app):
    harness = _start_two_radio_harness()
    try:
        first_radio = harness.rig_control
        harness.pref["radios"]["radio-2"]["host"] = "other.example"
        harness.pref["radios"]["radio-2"]["name"] = "Renamed Backup"
        harness._apply_active_radio()
        assert harness.rig_control is first_radio

        harness.pref["radios"]["radio-1"]["name"] = "Renamed Main"
        harness._apply_active_radio()
        assert harness.rig_control is first_radio

        harness.pref["radios"]["radio-1"]["sound_output"] = "USB Audio"
        harness._apply_active_radio()
        assert harness.rig_control is first_radio
        assert harness.voice_process.sounddevice == "USB Audio"

        harness.pref["radios"]["radio-1"]["port"] = 4599
        harness._apply_active_radio()
        assert harness.rig_control is not first_radio
        wait_until(lambda: harness.rig_control.online)
    finally:
        harness._stop_radio()


def test_removing_active_radio_falls_back_to_first_remaining(app):
    harness = _start_two_radio_harness()
    try:
        del harness.pref["radios"]["radio-1"]
        harness._apply_active_radio()
        assert harness.active_radio_key == "radio-2"
        assert harness.rig_control is not None
        wait_until(lambda: harness.rig_control.online)
        assert harness._radio_sound_output() == "Headphones"
    finally:
        harness._stop_radio()


def test_log_entry_menu_selects_radio_and_vfo(app):
    harness = _start_two_radio_harness()
    try:
        menu = harness._build_log_entry_menu()
        radio_menu, vfo_menu = menu.actions()
        assert radio_menu.text() == "Radio"
        assert vfo_menu.text() == "VFO"
        radio_actions = radio_menu.menu().actions()
        assert [action.text() for action in radio_actions] == ["Main Rig", "Backup Rig"]
        assert [action.isChecked() for action in radio_actions] == [True, False]

        radio_actions[1].trigger()
        wait_until(
            lambda: harness.active_radio_key == "radio-2"
            and harness.rig_control.online
            and len(harness.rig_control.vfos) == 2
        )
        assert harness.rig_control.active_vfo.id == "A"

        menu = harness._build_log_entry_menu()
        radio_menu, vfo_menu = menu.actions()
        assert [action.isChecked() for action in radio_menu.menu().actions()] == [
            False,
            True,
        ]
        vfo_actions = vfo_menu.menu().actions()
        assert [action.text() for action in vfo_actions] == ["VFO A", "VFO B"]
        assert [action.isChecked() for action in vfo_actions] == [True, False]

        vfo_actions[1].trigger()
        wait_until(lambda: harness.rig_control.active_vfo.id == "B")
        assert harness._bound_vfo is harness.rig_control.vfos[1]
    finally:
        harness._stop_radio()


def test_rediscovery_refreshes_vfo_label_without_frequency_change(app):
    harness = _start_two_radio_harness()
    try:
        active = harness.rig_control.active_vfo
        active.label = "Main"
        harness._on_vfos_changed()
        assert harness.vfo_label.text == "Main Rig · Main · 14032.0 · CW"
    finally:
        harness._stop_radio()
