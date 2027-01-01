"""LogEntry scaffold: view binding and host seams."""

import datetime
from types import SimpleNamespace

import pytest
from PyQt6 import QtCore, QtWidgets

from not1mm.__main__ import MainWindow
from not1mm.lib.band_mode_selector import BandModeSelector
from not1mm.lib.preferences import default_rotator_entry
from not1mm.logentry import EntryView, LogEntry, LogEntryWindow


@pytest.fixture(scope="module")
def app():
    instance = QtWidgets.QApplication.instance()
    return instance or QtWidgets.QApplication([])


class FakeHost:
    def __init__(self, pref=None, vfo=None):
        self.pref = {} if pref is None else pref
        self.rig_control = None
        self.rotator_window = None
        self.vfo = vfo
        self.use_esm = False
        self.contest = None
        self.macros = None

    def _active_vfo(self):
        return self.vfo


def test_log_entry_holds_host_and_preferences(app):
    pref = {"current_op": "W1AW"}
    host = FakeHost(pref)
    entry = LogEntry(host)

    assert entry.host is host
    assert entry.pref is pref
    assert entry.view is None

    explicit = {"current_op": "K1ABC"}
    assert LogEntry(host, pref=explicit).pref is explicit


def test_bind_view_exposes_entry_widgets(app):
    host = FakeHost()
    entry = LogEntry(host)
    callsign = SimpleNamespace(text=lambda: "W1AW")
    view = SimpleNamespace(callsign=callsign, cw_speed=20)

    returned = entry.bind_view(view)

    assert returned is view
    assert entry.view is view
    assert entry.callsign is callsign
    assert entry.cw_speed == 20
    with pytest.raises(AttributeError):
        _ = entry.missing_widget


def test_entry_view_adapter_forwards_to_its_source(app):
    source = SimpleNamespace(callsign="W1AW")
    view = EntryView(source)

    assert view.callsign == "W1AW"
    with pytest.raises(AttributeError):
        _ = view.missing_widget


def test_current_vfo_follows_host_selection(app):
    vfo_a = SimpleNamespace(label="VFO A")
    vfo_b = SimpleNamespace(label="VFO B")
    host = FakeHost(vfo=vfo_a)
    entry = LogEntry(host)

    assert entry.current_vfo() is vfo_a
    host.vfo = vfo_b
    assert entry.current_vfo() is vfo_b
    host.vfo = None
    assert entry.current_vfo() is None


def test_current_vfo_falls_back_to_radio_controller(app):
    vfo = SimpleNamespace(label="VFO A")
    host = SimpleNamespace(rig_control=SimpleNamespace(active_vfo=vfo))
    assert LogEntry(host).current_vfo() is vfo

    host = SimpleNamespace(active_vfo=vfo)
    assert LogEntry(host).current_vfo() is vfo

    assert LogEntry(SimpleNamespace()).current_vfo() is None


def test_current_rotator_uses_host_selection_and_falls_back(app):
    pref = {
        "rotators": {
            "tower": default_rotator_entry("Tower"),
            "backup": default_rotator_entry("Backup"),
        }
    }

    class RotatorHost:
        _current_rotator_key = MainWindow._current_rotator_key

        def __init__(self, selected):
            self.pref = pref
            self.rotator_window = (
                None if selected is None else SimpleNamespace(selected_key=selected)
            )

    host = RotatorHost("backup")
    entry = LogEntry(host)
    assert entry.current_rotator_key() == "backup"
    assert entry.current_rotator_target() == "backup"

    host.rotator_window = SimpleNamespace(selected_key="missing")
    assert entry.current_rotator_key() == "tower"

    host.rotator_window = None
    assert entry.current_rotator_key() == "tower"

    host.pref = {}
    assert entry.current_rotator_key() == "rotator-1"


def test_current_rotator_fallback_without_host_helper(app):
    pref = {"rotators": {"tower": default_rotator_entry("Tower")}}
    host = SimpleNamespace(
        pref=pref, rotator_window=SimpleNamespace(selected_key="missing")
    )
    entry = LogEntry(host)

    assert entry.current_rotator_key() == "tower"
    assert entry.current_rotator_target() == "tower"


def test_mainwindow_creates_and_binds_one_log_entry(app):
    window = QtWidgets.QMainWindow()
    window.pref = {}

    MainWindow._init_log_entry(window)

    assert isinstance(window.log_entry, LogEntry)
    assert window.log_entry.host is window
    assert isinstance(window.log_entry.view, LogEntryWindow)
    assert window.log_entry.callsign is not None
    assert window.log_entry.fields is not None
    assert window.dockWidgetArea(window.log_entry_window) == (
        QtCore.Qt.DockWidgetArea.TopDockWidgetArea
    )
    window.deleteLater()


def test_build_fields_replaces_callsign_and_updates_view(app):
    container = QtWidgets.QWidget()
    layout = QtWidgets.QHBoxLayout(container)
    frame = QtWidgets.QFrame(container)
    frame_layout = QtWidgets.QVBoxLayout(frame)
    label = QtWidgets.QLabel("Callsign", frame)
    label.setObjectName("CallSignTextLabel")
    edit = QtWidgets.QLineEdit(frame)
    edit.setObjectName("CallSignText")
    frame_layout.addWidget(label)
    frame_layout.addWidget(edit)
    layout.addWidget(frame)
    view = SimpleNamespace(
        horizontalLayout=layout,
        CallSignTextFrame=frame,
        _ui=SimpleNamespace(
            CallSignTextFrame=None,
            CallSignTextLabel=None,
            CallSignText=None,
        ),
    )
    entry = LogEntry(FakeHost())
    entry.bind_view(view)

    fields = entry.build_fields()

    assert entry.fields is fields
    assert entry.callsign is fields.callsign
    assert entry.extra_edits() == tuple(
        field.edit for field in fields if field.spec.column not in ("SNT", "RCV")
    )
    assert view.CallSignTextFrame is fields.callsign_frame
    assert view.CallSignTextLabel is fields.callsign_label
    assert view.CallSignText is fields.callsign
    assert view._ui.CallSignText is fields.callsign
    assert entry.exch_label is fields.last_field().label
    container.deleteLater()


def test_mainwindow_has_no_entry_compatibility_proxies():
    names = (
        "contact",
        "previous_contact",
        "clearinputs",
        "save_contact",
        "run_state",
        "cw_entry_visible",
        "esm_dict",
        "esm_call_sent",
        "sandpfreq",
        "current_sn",
        "current_widget_object",
        "is_dupe",
        "fields",
        "callsign",
        "extra_edits",
        "exch_label",
        "fkey_widgets",
        "next_field",
        "tab_next",
        "cw_speed",
        "cw_entry",
        "radioButton_run",
        "radioButton_sp",
        "history_info",
        "dupe_indicator",
        "log_it",
        "F1",
        "F12",
        "auto_cq",
        "auto_cq_delay",
        "process_macro",
        "process_function_key",
    )
    for name in names:
        assert not hasattr(MainWindow, name), name


def test_entry_button_colour_helpers_style_the_button(app):
    from not1mm.lib import catppuccin

    class Button:
        def __init__(self):
            self.style = "not empty"

        def setStyleSheet(self, style):  # noqa: N802
            self.style = style

    entry = LogEntry(FakeHost())
    button = Button()

    entry.make_button_green(button)
    assert button.style == (
        f"background-color: {catppuccin.GREEN}; color: {catppuccin.BASE};"
    )
    entry.make_button_blue(button)
    assert button.style == (
        f"background-color: {catppuccin.BLUE}; color: {catppuccin.BASE};"
    )
    entry.restore_button_color(button)
    assert button.style == ""

    # None is tolerated for disabled/missing macro slots.
    entry.make_button_blue(None)
    entry.make_button_green(None)


def test_esm_checks_pass_the_entry(app):
    calls = []
    host = FakeHost(pref={})
    host.use_esm = True
    host.contest = SimpleNamespace(
        UsesESM=True,
        process_esm=lambda entry, **kwargs: calls.append((entry, kwargs)),
    )
    entry = LogEntry(host)

    entry.check_esm()
    entry.check_esm_with_enter()

    assert calls == [
        (entry, {}),
        (entry, {"with_enter": True}),
    ]


def test_callsign_changes_do_not_use_removed_history_hooks(app):
    calls = []

    class Contest:
        def populate_history_info_line(self, entry):
            calls.append(("populate", entry))

        def check_call_history(self, entry):
            calls.append(("check", entry))

    class Callsign:
        def __init__(self, text):
            self._text = text

        def text(self):
            return self._text

        def cursorPosition(self):  # noqa: N802
            return len(self._text)

        def setText(self, text):  # noqa: N802
            self._text = text

        def setCursorPosition(self, position):  # noqa: N802
            ...

    host = FakeHost(pref={})
    host.contest = Contest()
    host.use_call_history = True
    host.lookup_service = None
    entry = LogEntry(host)
    entry.callsign = Callsign("W1AW")
    entry.get_sn = lambda: None
    entry.check_callsign = lambda _call: None
    entry._refresh_live_contact_status = lambda: None

    entry.callsign_changed()
    entry.callsign_commit()
    assert calls == []


def test_entry_owns_next_field_and_tab_next_state(app):
    host = FakeHost()
    host.next_field = "pointer from a previous main window"
    host.tab_next = {"stale": True}
    entry = LogEntry(host)

    assert entry.next_field is None
    assert entry.tab_next == {}


def test_update_esm_dict_uses_global_preferences_and_entry_keys(app):
    f1 = object()
    f2 = object()
    host = FakeHost(
        pref={"esm_cq": "F1", "esm_exch": "F2", "esm_qrz": "DISABLED"},
    )
    host.fkey_widgets = {"F1": f1, "F2": f2}
    entry = LogEntry(host)

    entry.update_esm_dict()

    assert entry.esm_dict["CQ"] is f1
    assert entry.esm_dict["EXCH"] is f2
    assert entry.esm_dict["QRZ"] is None
    assert entry.esm_dict["AGN"] is None


def test_contact_status_and_dupe_indicator_update_entry_widgets(app):
    class Widget:
        def __init__(self):
            self.text = ""
            self.style = ""

        def setText(self, text):  # noqa: N802
            self.text = text

        def setStyleSheet(self, style):  # noqa: N802
            self.style = style

    class Color:
        def __init__(self, name):
            self._name = name

        def name(self):
            return self._name

    colors = SimpleNamespace(
        alert=Color("alert"),
        mult1=Color("mult1"),
        mult2=Color("mult2"),
        mult3=Color("mult3"),
    )
    host = FakeHost()
    host.spot_colors = colors
    dupe = Widget()
    callsign = Widget()
    view = SimpleNamespace(dupe_indicator=dupe, callsign=callsign)
    entry = LogEntry(host)
    entry.bind_view(view)

    entry._show_contact_status(
        SimpleNamespace(is_invalid=False, is_dupe=True, mults=[], reason="")
    )
    assert dupe.text == "Dupe"
    assert "alert" in dupe.style
    assert callsign.style == dupe.style
    assert entry.is_dupe is False

    entry._contact_info = SimpleNamespace(is_dupe=True)
    assert entry.is_dupe is True

    entry._show_contact_status(None)
    assert dupe.text == ""


def test_status_text_and_vfo_label_helpers_update_view(app):
    class Label:
        def __init__(self):
            self.text = ""
            self.visible = None

        def setText(self, text):  # noqa: N802
            self.text = text

        def show(self):
            self.visible = True

        def hide(self):
            self.visible = False

    heading = Label()
    history = Label()
    dx_entity = Label()
    vfo_label = Label()
    host = FakeHost()
    host._radio_display_name = lambda: "Main Rig"
    view = SimpleNamespace(
        heading_distance=heading,
        history_info=history,
        dx_entity=dx_entity,
        vfo_label=vfo_label,
    )
    entry = LogEntry(host)
    entry.bind_view(view)

    entry.set_heading_distance("Hdg 123")
    assert heading.text == "Hdg 123"
    entry.clear_status_text()
    assert heading.text == history.text == dx_entity.text == ""

    entry.set_call_history_visible(True)
    assert history.visible is True
    entry.set_call_history_visible(False)
    assert history.visible is False

    vfo = SimpleNamespace(label="VFO A", freq=14032000, mode="CW")
    entry._update_vfo_label(vfo)
    assert vfo_label.text == "Main Rig · VFO A · 14032.0 · CW"
    entry._update_vfo_label(None)
    assert vfo_label.text == ""


def test_run_sp_state_buttons_and_preferences(app, monkeypatch):
    class RadioButton:
        def __init__(self, checked=False):
            self.checked = checked
            self.sibling = None

        def isChecked(self):  # noqa: N802
            return self.checked

        def setChecked(self, checked):  # noqa: N802
            self.checked = bool(checked)
            if self.checked and self.sibling is not None:
                self.sibling.checked = False

    saved = []
    reads = []
    monkeypatch.setattr("not1mm.logentry.Preferences.save", lambda: saved.append(True))
    host = FakeHost(pref={"run_state": False})
    host.radioButton_run = RadioButton(False)
    host.radioButton_sp = RadioButton(True)
    host.radioButton_run.sibling = host.radioButton_sp
    host.radioButton_sp.sibling = host.radioButton_run
    host.macros = SimpleNamespace(read=lambda: reads.append(True))
    entry = LogEntry(host)
    entry.bind_view(host)

    entry.apply_cw_preferences()
    assert entry.run_state is False
    assert host.radioButton_sp.isChecked() is True

    entry.set_running(True)
    assert entry.run_state is True
    assert host.radioButton_run.isChecked() is True
    assert host.radioButton_sp.isChecked() is False
    assert entry.pref["run_state"] is True
    assert saved == [True]
    assert reads == [True]

    entry.toggle_run_sp()
    assert entry.run_state is False
    assert host.radioButton_sp.isChecked() is True
    assert entry.pref["run_state"] is False
    assert len(saved) == 2


def test_cw_speed_updates_preferences_and_host_cw_radio(app):
    class SpinBox:
        def __init__(self, value=20):
            self._value = value
            self.values = []

        def value(self):
            return self._value

        def setValue(self, value):  # noqa: N802
            self._value = value
            self.values.append(value)

    class FakeCw:
        servertype = 1

        def __init__(self):
            self.speed = 20
            self.sent = []
            self.winkeyer_speeds = []

        def sendcw(self, text):
            self.sent.append(text)

        def set_winkeyer_speed(self, speed):
            self.winkeyer_speeds.append(speed)

    rig_speeds = []
    host = FakeHost(pref={"cw_speed": 20})
    host.cw_speed = SpinBox(20)
    host.cw = FakeCw()
    host.rig_control = SimpleNamespace(set_cw_speed=rig_speeds.append)
    host._radio_cw_type = lambda: "cat"
    entry = LogEntry(host)
    entry.bind_view(host)

    host.cw_speed._value = 32
    entry.cwspeed_spinbox_changed()
    assert entry.pref["cw_speed"] == 32
    assert host.cw.speed == 32
    assert host.cw.sent == ["\x1b232"]
    assert rig_speeds == [32]

    entry.set_cw_speed(25)
    assert host.cw_speed.value() == 25
    assert host.cw_speed.values == [25]


def test_cw_entry_toggles_and_sends_text(app):
    class CwEntry:
        def __init__(self):
            self._text = ""
            self.shown = False
            self.focus = False

        def text(self):
            return self._text

        def clear(self):
            self._text = ""

        def show(self):
            self.shown = True

        def hide(self):
            self.shown = False

        def setFocus(self):  # noqa: N802
            self.focus = True

        def clearFocus(self):  # noqa: N802
            self.focus = False

    class FakeCw:
        def __init__(self):
            self.sent = []

        def sendcw(self, text):
            self.sent.append(text)

    host = FakeHost()
    host.cw_entry = CwEntry()
    host.cw = FakeCw()
    host._radio_cw_type = lambda: "cwdaemon"
    entry = LogEntry(host)
    entry.bind_view(host)

    entry.toggle_cw_entry()
    assert entry.cw_entry_visible is True
    assert host.cw_entry.shown is True
    assert host.cw_entry.focus is True

    host.cw_entry._text = "CQ"
    entry.handle_text_change()
    assert host.cw.sent == ["CQ"]
    assert entry.oldtext == "CQ"

    host.cw_entry._text = "C"
    entry.handle_text_change()
    assert host.cw.sent == ["CQ"]
    assert entry.oldtext == "C"

    entry.toggle_cw_entry()
    assert entry.cw_entry_visible is False
    assert host.cw_entry.shown is False


def test_auto_cq_progress_invokes_f1_and_stops(app):
    class Widget:
        def __init__(self):
            self.shown = False
            self.value = None

        def show(self):
            self.shown = True

        def hide(self):
            self.shown = False

        def setValue(self, value):  # noqa: N802
            self.value = value

    called = []
    host = FakeHost(pref={"auto_cq_interval": 1})
    host.leftdot = Widget()
    host.cwprogressBar = Widget()
    host.F1 = object()
    entry = LogEntry(host)
    entry.bind_view(host)
    entry.fkey_widgets = {"F1": host.F1}
    entry.process_function_key = lambda button, rttysendrx=True: called.append(button)
    entry.auto_cq_delay = 1000
    start = datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC)

    entry.start_auto_cq(start)
    assert entry.auto_cq is True
    assert host.leftdot.shown is True
    assert host.cwprogressBar.shown is True
    assert host.cwprogressBar.value == 100

    entry.radio_housekeeping(start + datetime.timedelta(milliseconds=250))
    assert host.cwprogressBar.value == 75
    assert called == []

    due = start + datetime.timedelta(milliseconds=1001)
    entry.radio_housekeeping(due)
    assert host.cwprogressBar.value == 0
    assert called == [host.F1]
    assert entry.auto_cq_then == due
    assert entry.auto_cq_time == due + datetime.timedelta(milliseconds=1000)

    entry.stop_auto_cq()
    assert entry.auto_cq is False
    assert host.leftdot.shown is False
    assert host.cwprogressBar.shown is False


def test_apply_cw_preferences_reads_run_state_and_auto_cq_delay(app):
    host = FakeHost(pref={"run_state": True, "auto_cq_interval": 7})
    host.radioButton_run = SimpleNamespace(
        checked=False,
        isChecked=lambda: False,
        setChecked=lambda value: setattr(host.radioButton_run, "checked", value),
    )
    host.radioButton_sp = SimpleNamespace(
        checked=False,
        isChecked=lambda: False,
        setChecked=lambda value: setattr(host.radioButton_sp, "checked", value),
    )
    entry = LogEntry(host)
    entry.bind_view(host)

    entry.apply_cw_preferences()

    assert entry.run_state is True
    assert host.radioButton_run.checked is True
    assert entry.auto_cq_delay == 7000


class _Widget:
    def __init__(self):
        self.text = ""
        self.style = ""
        self.shown = None

    def setText(self, text):  # noqa: N802
        self.text = text

    def setStyleSheet(self, style):  # noqa: N802
        self.style = style

    def show(self):
        self.shown = True

    def hide(self):
        self.shown = False


class _Callsign(_Widget):
    def __init__(self, text=""):
        self._text = text
        self.style = ""
        self.cleared = 0
        self.focused = 0

    def text(self):
        return self._text

    def clear(self):
        self._text = ""
        self.cleared += 1

    def setFocus(self):  # noqa: N802
        self.focused += 1


class _Fields:
    def __init__(self):
        self.cleared = 0

    def clear_exchange(self):
        self.cleared += 1

    def report_edits(self):
        return []


class _Window:
    def __init__(self):
        self.messages = []

    def msg_from_main(self, msg):
        self.messages.append(msg)


def test_clearinputs_resets_entry_and_notifies_windows(app):
    class Contest:
        name = "CQ WW CW"
        cabrillo_name = "CQ-WW-CW"

        def __init__(self):
            self.reset = 0

        def show_mults(self):
            return 2

        def show_qso(self):
            return 3

        def calc_score(self):
            return 4

        def reset_label(self, entry):
            self.reset += 1

    host = FakeHost(pref={"current_op": "W1AW"})
    host.database = SimpleNamespace(empty_contact={"Call": "", "Band": 0.0})
    host.contest = Contest()
    host.contest_settings = {}
    host.station = {"Call": "K1ABC"}
    host.n1mm = None
    host.current_mode = "CW"
    host.score = _Widget()
    host.heading_distance = _Widget()
    host.history_info = _Widget()
    host.dx_entity = _Widget()
    host.dupe_indicator = _Widget()
    host.callsign = _Callsign("W1AW")
    host.log_window = _Window()
    host.bandmap_window = _Window()
    host.check_window = _Window()
    entry = LogEntry(host)
    entry.bind_view(host)
    entry.fields = _Fields()
    entry._contact_info = object()
    entry._entry_prefill = ({"Call": "X"}, frozenset())

    entry.clearinputs()

    assert entry.contact == {"Call": "", "Band": 0.0}
    assert entry.contact is not host.database.empty_contact
    assert entry._contact_info is None
    assert entry._entry_prefill == ({}, frozenset())
    assert host.callsign.cleared == 1
    assert host.callsign.focused == 1
    assert entry.fields.cleared == 1
    assert host.score.text == "3 QSO, 2 mult, score: 4"
    assert host.heading_distance.text == ""
    assert host.history_info.text == ""
    assert host.dx_entity.text == ""
    assert host.contest.reset == 1
    message = {"cmd": "CALLCHANGED", "call": ""}
    assert host.log_window.messages == [message]
    assert host.bandmap_window.messages == [message]
    assert host.check_window.messages == [message]


@pytest.mark.parametrize(
    ("entry_contact", "expected_band"),
    [
        ({}, 14.0),
        # Saved without a VFO change since clearinputs().
        ({"Band": 0.0}, 14.0),
        # Set by ft8_handler() from the packet.
        ({"Band": "50.0"}, "50.0"),
    ],
)
def test_save_contact_builds_persists_and_clears_entry(
    app, monkeypatch, entry_contact, expected_band
):
    class Contest:
        name = "CQ WW CW"
        cabrillo_name = "CQ-WW-CW"
        ZoneType = "CQ"
        UsesESM = False

        def __init__(self):
            self.calls = []
            self.entries = []
            self.reset = 0

        def set_contact_vars(self, contact, entry):
            self.calls.append("set_contact_vars")
            self.entries.append(entry)
            contact["SNT"] = "599"

        def fill_fixed_sent_exchange(self, contact, entry):
            self.calls.append("fill_fixed")
            self.entries.append(entry)

        def prepare_contact(self, contact, entry):
            self.calls.append("prepare")
            self.entries.append(entry)

        def before_log_contact(self, contact, entry):
            self.calls.append("before")
            self.entries.append(entry)

        def mark_multipliers(self, contact, info):
            self.calls.append("mark_mults")

        def after_log_contact(self, contact, entry):
            self.calls.append("after")
            self.entries.append(entry)

        def show_mults(self):
            return 0

        def show_qso(self):
            return 0

        def calc_score(self):
            return 0

        def reset_label(self, entry):
            self.reset += 1

    class Database:
        empty_contact = {}

        def __init__(self):
            self.logged = []

        def log_contact(self, contact):
            self.logged.append(dict(contact))

    filled = []
    built = []

    def fill_country_facts(_host, call, contact, zone_type):
        filled.append((call, zone_type))
        contact["CountryPrefix"] = "K"
        contact["Continent"] = "NA"

    def build(_host, contest, call, contact=None, entry=None):
        built.append(call)
        return SimpleNamespace(points=1)

    monkeypatch.setattr(
        "not1mm.logentry.contact_info.fill_country_facts", fill_country_facts
    )
    monkeypatch.setattr("not1mm.logentry.contact_info.build", build)

    marked = []
    spots = []
    rtc = []
    host = FakeHost(pref={"contest": "1", "current_op": "W1AW"})
    host.contest = Contest()
    host.contest_settings = {}
    host.station = {"Call": "K1ABC", "RoverQTH": "DM13"}
    host.RoverLocation = "FN42"
    host.database = Database()
    host.n1mm = None
    host.spots = SimpleNamespace(
        contact_logged=lambda contest, contact: spots.append(dict(contact))
    )
    host.current_mode = "CW"
    host.score = _Widget()
    host.heading_distance = _Widget()
    host.history_info = _Widget()
    host.dx_entity = _Widget()
    host.dupe_indicator = _Widget()
    host.callsign = _Callsign("W1AW")
    host.log_window = _Window()
    host.check_window = _Window()
    host.statistics_window = _Window()
    host.dxcc_window = _Window()
    host.zone_window = _Window()
    host.multiplier_window = _Window()
    host.rate_window = _Window()
    host.radio_state = {"vfoa": 14030000, "mode": "CW", "logged_band": "14.0"}

    def mark_spot(comment="", **kwargs):
        marked.append((comment, kwargs.get("marked", False)))

    host.mark_spot = mark_spot
    host.update_rtc_xml = lambda: rtc.append(True)
    host.show_message_box = lambda *args, **kwargs: None
    entry = LogEntry(host)
    entry.bind_view(host)
    entry.fields = _Fields()
    entry.contact = dict(entry_contact)
    entry.previous_contact = {}
    entry.current_sn = "9"
    entry.run_state = False

    entry.save_contact()

    assert len(host.database.logged) == 1
    contact = host.database.logged[0]
    assert contact["Call"] == "W1AW"
    assert contact["Freq"] == 14030.0
    assert contact["QSXFreq"] == 14030.0
    assert contact["Band"] == expected_band
    assert contact["Mode"] == "CW"
    assert contact["ContestName"] == "CQ-WW-CW"
    assert contact["ContestNR"] == "1"
    assert contact["StationPrefix"] == "K1ABC"
    assert contact["WPXPrefix"] == "W1"
    assert contact["IsRunQSO"] is False
    assert contact["Operator"] == "W1AW"
    assert contact["RoverLocation"] == "FN42"
    assert contact["CountryPrefix"] == "K"
    assert filled == [("W1AW", "CQ")]
    assert built == ["W1AW"]
    assert host.contest.calls == [
        "set_contact_vars",
        "fill_fixed",
        "prepare",
        "before",
        "mark_mults",
        "after",
    ]
    assert host.contest.entries == [entry] * 5
    assert spots and spots[0]["Call"] == "W1AW"
    assert marked == [("CW", False)]
    assert entry.previous_contact["Call"] == "W1AW"
    assert entry.previous_contact is not entry.contact
    assert entry.current_sn is None
    assert entry.contact == {}
    assert host.callsign.cleared == 1
    assert rtc == [True]
    clear_message = {"cmd": "CALLCHANGED", "call": ""}
    assert host.log_window.messages == [clear_message, {"cmd": "UPDATELOG"}]
    assert host.check_window.messages == [clear_message, {"cmd": "UPDATELOG"}]
    for window in (
        host.statistics_window,
        host.dxcc_window,
        host.zone_window,
        host.multiplier_window,
        host.rate_window,
    ):
        assert window.messages == [{"cmd": "UPDATELOG"}]


def test_band_selector_click_tunes_and_changes_mode(app):
    freqs = []
    modes = []
    host = FakeHost(pref={})
    host.rig_control = SimpleNamespace(last_cw_mode="CW-U", last_data_mode="RTTY")
    host.get_band_memory = lambda _key: {"20m|CW": "14030000"}
    host._active_band_memory_key = lambda: "vfoa"
    host.change_freq = freqs.append
    host.change_mode = lambda mode, intended_freq=None: modes.append(
        (mode, intended_freq)
    )
    entry = LogEntry(host)
    entry.bind_view(host)
    selector = BandModeSelector()
    entry.bind_band_mode_selector(selector)
    entry.configure_band_modes(
        SimpleNamespace(Mode="CW", Bands=(14,)),
        {"ModeCategory": "CW"},
        host.pref,
    )

    selector.button_for("CW", "20m").click()

    assert freqs == ["14030.0"]
    assert modes == [("CW-U", 14030000)]


def test_configure_band_modes_updates_selector_from_contest(app):
    host = FakeHost(pref={"bands": ["40m", "20m"]})
    host.contest = SimpleNamespace(Mode="CW", Bands=(3.5, 7, 14))
    host.contest_settings = {"ModeCategory": "CW"}
    host.radio_state = {"mode": "FM"}
    host.current_mode = "CW"
    entry = LogEntry(host)
    entry.bind_view(host)
    selector = BandModeSelector()
    entry.bind_band_mode_selector(selector)

    columns = entry.configure_band_modes(host.contest, host.contest_settings, host.pref)

    assert tuple(column.mode for column in columns) == ("CW", "FM")
    assert columns[0].bands == ("40m", "20m")
    assert selector.columns() == ("CW", "FM")
    assert selector.button_for("CW", "40m") is not None
    assert selector.button_for("CW", "20m") is not None
    assert selector.button_for("CW", "160m") is None
    assert selector.button_for("FM", "20m") is not None
    assert selector.button_for("SSB", "15m") is None
    assert selector.button_for("RTTY", "20m") is None


def test_configure_band_modes_uses_preferences_and_radio_mode(app):
    host = FakeHost(pref={"bands": ["20m", "15m"]})
    host.contest = SimpleNamespace(Mode="SSB", Bands=())
    host.contest_settings = {"ModeCategory": "SSB"}
    host.current_mode = "CW"
    entry = LogEntry(host)
    entry.bind_view(host)
    selector = BandModeSelector()
    entry.bind_band_mode_selector(selector)

    columns = entry.configure_band_modes()

    assert tuple(column.mode for column in columns) == ("CW", "SSB")
    assert columns[0].bands == ("20m", "15m")
    assert selector.columns() == ("CW", "SSB")
    assert selector.button_for("CW", "20m") is not None
    assert selector.button_for("SSB", "15m") is not None


def test_band_indicator_highlights_selector_button(app):
    host = FakeHost(pref={"bands": ["20m", "15m"]})
    host.current_mode = "CW"
    entry = LogEntry(host)
    entry.bind_view(host)
    selector = BandModeSelector()
    entry.bind_band_mode_selector(selector)
    entry.configure_band_modes()

    entry.set_band_indicator("20m")
    assert selector.button_for("CW", "20m").isChecked() is True

    host.current_mode = "SSB"
    entry.set_band_indicator("15m")
    assert selector.button_for("CW", "20m").isChecked() is False
    assert selector.button_for("SSB", "15m").isChecked() is True

    entry.set_band_indicator("")
    assert not any(button.isChecked() for button in selector.buttons.values())


def test_apply_band_preferences_defaults_and_refreshes_selector(app):
    host = FakeHost(pref={"bands": []})
    host.current_mode = "CW"
    entry = LogEntry(host)
    entry.bind_view(host)
    selector = BandModeSelector()
    entry.bind_band_mode_selector(selector)

    entry.apply_band_preferences()

    assert entry.pref["bands"] == ["160m", "80m", "40m", "20m", "15m", "10m"]
    assert selector.button_for("CW", "160m") is not None
    assert selector.button_for("CW", "6m") is None

    host.current_mode = "CW"
    entry.set_band_indicator("40m")
    entry.pref["bands"] = ["40m"]
    entry.apply_band_preferences()

    assert selector.button_for("CW", "160m") is None
    assert selector.button_for("CW", "40m") is not None
    assert selector.button_for("CW", "40m").isChecked() is True


class _Edit:
    def __init__(self, text=""):
        self._text = text

    def text(self):
        return self._text


class _MacroFields:
    def __init__(self):
        self.values = {
            "RCVText": "59",
            "RcvNrText": "123",
            "Exchange1Text": "14",
            "MiscText": "M",
            "SectText": "TX",
            "GridSquareText": "DM13",
            "NameText": "Bob",
            "CommentText": "hi",
            "SNTText": "599",
        }

    def edit(self, name):
        if name == "SentNr":
            return None
        if name in self.values:
            return _Edit(self.values[name])
        return None

    def by_column(self, column):
        if column == "SentNr":
            return SimpleNamespace(edit=_Edit("7"))
        return None


def test_process_macro_uses_entry_context_and_actions(app):
    calls = []
    ptt = []
    marked_calls = []
    spotted = []
    voice = []
    host = FakeHost(pref={})
    host.contest_settings = {"SentExchange": "EX"}
    host.station = {"Call": "K1ABC", "GridSquare": "DM13"}
    host.database = SimpleNamespace(get_last_serial=lambda: {"serial_nr": "4"})
    host.format_serial = lambda serial, cut=True: f"ser({serial},{cut})"
    host.format_rst = lambda rst, cut=True: f"rst({rst},{cut})"
    host.ptt_on = lambda: ptt.append("on")
    host.ptt_off = lambda: ptt.append("off")

    def mark_spot(comment="", marked=False):
        marked_calls.append((comment, marked))

    host.mark_spot = mark_spot
    host.spot_dx = lambda: spotted.append(True)
    host.current_mode = "CW"
    host.n1mm = None
    host.rig_control = SimpleNamespace(
        get_ptt=lambda: "0",
        sendvoicememory=lambda memoryspot: voice.append(memoryspot),
    )
    entry = LogEntry(host)
    entry.callsign = _Edit("W1AW")
    entry.fields = _MacroFields()
    entry.previous_contact = {"Call": "K2ABC"}
    entry.current_sn = "5"
    entry.extra_edits = lambda: (_Edit("14"), _Edit("TX"))
    entry.set_running = lambda run: calls.append(("run", run))
    entry.save_contact = lambda: calls.append("logit")
    entry.clearinputs = lambda: calls.append("wipe")

    macro = (
        "{HISCALL} {RCV} {EXCHANGE1} {OTHER1} {OTHER2} {SNT} {SENTNR} "
        "{MYCALL} {MYGRID} {EXCH} #{PREVCALL} {PREVNR} "
        "{TX} {RX} {MARK} {SPOT} {RUN} {SANDP} {LOGIT} {WIPE} {VOICE2}"
    )
    result = entry.process_macro(macro)

    assert "W1AW" in result
    assert "59" in result
    assert "14" in result
    assert "TX" in result
    assert "rst(599,True)" in result
    assert "ser(7,True)" in result
    assert "K1ABC" in result
    assert "DM13" in result
    assert "EX" in result
    assert "ser(5,True)" in result
    assert "K2ABC" in result
    assert "ser(004,True)" in result
    assert ptt == ["on", "off"]
    assert marked_calls == [("CW", True)]
    assert spotted == [True]
    assert calls == ["logit", ("run", True), ("run", False), "wipe"]
    assert voice == [2]


def test_process_function_key_uses_invoking_entry(app):
    class Button:
        def __init__(self, text, tooltip):
            self._text = text
            self._tooltip = tooltip

        def text(self):
            return self._text

        def toolTip(self):
            return self._tooltip

    sent = []
    cqs = []
    host = FakeHost(pref={})
    host.contest_settings = {}
    host.station = {"Call": "K1ABC", "GridSquare": "DM13"}
    host.database = SimpleNamespace(get_last_serial=lambda: {"serial_nr": "1"})
    host.format_serial = lambda serial, cut=True: "001"
    host.format_rst = lambda rst, cut=True: rst
    host._is_phone_mode = lambda: False
    host.radio_state = {"mode": "CW"}
    host._radio_cw_type = lambda: "cwdaemon"
    host.cw = SimpleNamespace(sendcw=sent.append)
    host.n1mm = None
    host.mark_cq = lambda: cqs.append(True)
    entry = LogEntry(host)
    entry.callsign = _Edit("W1AW")
    entry.fields = _MacroFields()
    entry.extra_edits = lambda: ()
    button = Button("F1: CQ", "CQ {HISCALL}")
    entry.fkey_widgets = {"F1": button}
    entry.run_state = True

    entry.process_function_key(button)

    assert sent == ["CQ W1AW "]
    assert cqs == [True]


class _Signal:
    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)

    def emit(self, *args):
        for slot in self.slots:
            slot(*args)


class _Button:
    def __init__(self):
        self.clicked = _Signal()
        self.customContextMenuRequested = _Signal()
        self.enabled = True
        self.policy = None

    def setEnabled(self, enabled):  # noqa: N802
        self.enabled = enabled

    def setContextMenuPolicy(self, policy):  # noqa: N802
        self.policy = policy

    def show(self):
        self.visible = True

    def hide(self):
        self.visible = False


def test_command_buttons_dispatch_to_entry_and_host_actions(app):
    called = []
    host = FakeHost(pref={})
    host.current_mode = "CW"
    host.save_marker = None
    host.statusbar = SimpleNamespace(
        clearMessage=lambda: called.append(("clear_msg", True))
    )
    host.stop_all = lambda *args: called.append("stop_all")
    host.mark_spot = lambda comment="", marked=False: called.append(
        ("mark", comment, marked)
    )
    host.spot_dx = lambda *args: called.append("spot")
    entry = LogEntry(host)
    entry.bind_view(host)
    host.log_entry = entry
    entry.clearinputs = lambda *args: called.append("clear")
    buttons = {
        name: _Button() for name in ("log_it", "wipe", "esc_stop", "mark", "spot_it")
    }
    for name, button in buttons.items():
        setattr(host, name, button)
    entry.save_contact = lambda *args: called.append("save")

    entry.bind_command_buttons()
    for name in buttons:
        buttons[name].clicked.emit(False)

    assert called == [
        "save",
        "clear",
        ("clear_msg", True),
        "stop_all",
        ("mark", "CW", True),
        "spot",
    ]


def test_macro_buttons_bind_click_and_context_menu_to_entry(app):
    entry_calls = []
    edit_calls = []
    host = FakeHost(pref={})
    host.macros = SimpleNamespace(
        edit=lambda entry, key: edit_calls.append((entry, key))
    )
    entry = LogEntry(host)
    entry.bind_view(host)
    buttons = {f"F{i}": _Button() for i in range(1, 13)}
    for name, button in buttons.items():
        setattr(host, name, button)
    entry.process_function_key = lambda widget: entry_calls.append(widget)

    entry.bind_macro_buttons()
    buttons["F1"].clicked.emit(False)
    buttons["F1"].customContextMenuRequested.emit(0)

    assert entry.fkey_widgets is not None
    assert entry.fkey_widgets["F1"] is buttons["F1"]
    assert entry_calls == [buttons["F1"]]
    assert edit_calls == [(entry, buttons["F1"])]


def test_show_macro_and_command_buttons_follow_preferences(app, monkeypatch):
    monkeypatch.setattr("not1mm.logentry.has_output_device", lambda _device: True)
    host = FakeHost(pref={"cw_macros": True, "command_buttons": True})
    host._is_phone_mode = lambda: False
    host._radio_sound_output = lambda: "default"
    host.voice_output_available = False
    row1 = _Button()
    row2 = _Button()
    commands = _Button()
    host.Button_Row1 = row1
    host.Button_Row2 = row2
    host.Command_Buttons = commands
    fkeys = {f"F{i}": _Button() for i in range(1, 13)}
    for name, button in fkeys.items():
        setattr(host, name, button)
    entry = LogEntry(host)
    entry.bind_view(host)
    entry.fkey_widgets = fkeys

    entry.show_CW_macros()
    entry.show_command_buttons()
    assert row1.visible is True and row2.visible is True
    assert commands.visible is True
    assert all(button.enabled for button in fkeys.values())

    entry.pref["cw_macros"] = False
    entry.pref["command_buttons"] = False
    entry.show_CW_macros()
    entry.show_command_buttons()
    assert row1.visible is False and row2.visible is False
    assert commands.visible is False


def test_shutdown_and_display_helpers(app):
    class Widget:
        def __init__(self):
            self.shown = None
            self.pixmap = None

        def show(self):
            self.shown = True

        def hide(self):
            self.shown = False

        def setPixmap(self, pixmap):  # noqa: N802
            self.pixmap = pixmap

        def setValue(self, value):  # noqa: N802
            self.value = value

    host = FakeHost(pref={})
    host.cw_speed = Widget()
    host.server_icon = Widget()
    host.leftdot = Widget()
    host.cwprogressBar = Widget()
    entry = LogEntry(host)
    entry.bind_view(host)

    entry.set_cw_speed_visible(True)
    assert host.cw_speed.shown is True
    entry.set_cw_speed_visible(False)
    assert host.cw_speed.shown is False

    entry.set_server_icon(True, "pixmap")
    assert host.server_icon.shown is True
    assert host.server_icon.pixmap == "pixmap"
    entry.set_server_icon_pixmap("other")
    assert host.server_icon.pixmap == "other"
    entry.set_server_icon(False, "third")
    assert host.server_icon.shown is False
    assert host.server_icon.pixmap == "third"

    entry.start_auto_cq()
    entry.shutdown()
    assert entry.auto_cq is False
    assert host.leftdot.shown is False
    assert host.cwprogressBar.shown is False
