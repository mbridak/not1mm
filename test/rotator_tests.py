"""Rotator window selection, lazy connection and title behavior."""

from types import SimpleNamespace

import pytest
from PyQt6 import QtGui, QtWidgets

from not1mm.lib.preferences import default_rotator_entry
from not1mm.lib.rot_interface import RotatorInterface
from not1mm import rotator as rotator_module
from not1mm.rotator import RotatorWindow


@pytest.fixture(scope="module")
def app():
    instance = QtWidgets.QApplication.instance()
    return instance or QtWidgets.QApplication([])


class FakeRotatorInterface:
    instances = []
    available = True

    def __init__(self, host="127.0.0.1", port=4533, *, connect=True):
        self.host = host
        self.port = port
        self.connected = False
        self.connect_calls = 0
        self.disconnect_calls = 0
        self.host_calls = []
        self.commands = []
        if connect:
            self.connect()
        self.__class__.instances.append(self)

    def connect(self):
        self.connect_calls += 1
        self.connected = self.available

    def disconnect(self):
        self.disconnect_calls += 1
        self.connected = False

    def set_host_port(self, host, port, *, connect=True):
        self.host = host
        self.port = port
        self.host_calls.append((host, port, connect))
        self.disconnect()
        if connect:
            self.connect()

    def get_position(self):
        return (123.0, 0.0)

    def send_command(self, command):
        self.commands.append(command)
        return "RPRT 0"


@pytest.fixture
def window_factory(app, monkeypatch):
    monkeypatch.setattr(rotator_module, "RotatorInterface", FakeRotatorInterface)
    monkeypatch.setattr(RotatorWindow, "redrawMap", lambda self: None)
    FakeRotatorInterface.instances.clear()
    FakeRotatorInterface.available = True
    windows = []

    def make(rotators=None, selected_key=None):
        pref = {
            "rotators": rotators
            or {
                "tower": default_rotator_entry("Tower"),
                "backup": {
                    **default_rotator_entry("Backup"),
                    "host": "backup.local",
                    "port": 4534,
                },
            }
        }
        window = RotatorWindow(
            QtGui.QAction("Rotator", None),
            pref,
            selected_key=selected_key,
        )
        windows.append(window)
        return window, pref

    yield make
    for window in windows:
        window.watch_timer.stop()
        window.deleteLater()


def test_rotator_window_loads_selected_entry_without_connecting(window_factory):
    window, _pref = window_factory(selected_key="backup")

    assert window.selected_key == "backup"
    assert window.host == "backup.local"
    assert window.port == 4534
    assert window.rotator_name == "Backup"
    assert window.windowTitle() == "Rotator: Backup"
    interface = FakeRotatorInterface.instances[0]
    assert interface.connect_calls == 0
    assert interface.connected is False


def test_rotator_connects_only_while_active(window_factory):
    window, _pref = window_factory(selected_key="tower")
    interface = FakeRotatorInterface.instances[0]

    window.setActive(True)
    assert interface.connect_calls == 1
    assert interface.connected is True

    window.setActive(False)
    assert interface.connected is False
    assert interface.disconnect_calls == 1


def test_rotator_menu_lists_configured_rotators_and_selects(window_factory):
    window, _pref = window_factory(selected_key="tower")
    menu = window._build_rotator_menu()
    actions = menu.actions()
    assert [action.text() for action in actions] == ["Tower", "Backup"]
    assert [action.isChecked() for action in actions] == [True, False]

    actions[1].trigger()
    assert window.selected_key == "backup"
    assert window.host == "backup.local"
    assert window.port == 4534
    assert window.windowTitle() == "Rotator: Backup"
    interface = FakeRotatorInterface.instances[0]
    assert interface.host_calls == [("backup.local", 4534, False)]
    assert interface.connect_calls == 0
    assert window.select_rotator("missing") is False


def test_selecting_rotator_reconnects_only_when_active(window_factory):
    window, _pref = window_factory(selected_key="tower")
    interface = FakeRotatorInterface.instances[0]
    window.setActive(True)
    assert interface.connect_calls == 1

    assert window.select_rotator("backup") is True
    assert interface.host_calls == [("backup.local", 4534, True)]
    assert interface.connect_calls == 2
    assert interface.connected is True

    assert window.select_rotator("backup") is True
    assert interface.host_calls == [("backup.local", 4534, True)]
    assert interface.connect_calls == 2


def test_rotator_title_includes_selected_name_and_azimuth(window_factory):
    window, _pref = window_factory(selected_key="tower")
    window.antennaNeedle = SimpleNamespace(
        setRotation=lambda value: None, show=lambda: None, hide=lambda: None
    )
    window.set_antenna_azimuth(123.0)
    assert window.windowTitle() == "Rotator: Tower: 123°"
    window.set_antenna_azimuth(None)
    assert window.windowTitle() == "Rotator: Tower"


def test_unavailable_rotator_stays_usable(window_factory):
    FakeRotatorInterface.available = False
    window, _pref = window_factory(selected_key="tower")
    interface = FakeRotatorInterface.instances[0]

    window.setActive(True)
    assert interface.connected is False
    window.stop()
    assert interface.commands == []

    assert window.select_rotator("backup") is True
    assert window.windowTitle() == "Rotator: Backup"
    window.check_rotator()
    assert interface.connect_calls >= 2


def test_refresh_config_falls_back_when_selected_rotator_removed(window_factory):
    window, pref = window_factory(selected_key="backup")
    interface = FakeRotatorInterface.instances[0]

    del pref["rotators"]["backup"]
    window.refresh_config()
    assert window.selected_key == "tower"
    assert window.host == "localhost"
    assert window.port == 4533
    assert window.windowTitle() == "Rotator: Tower"
    assert interface.host_calls == [("localhost", 4533, False)]


def test_rotator_interface_connects_only_when_requested(monkeypatch):
    calls = []
    monkeypatch.setattr(
        RotatorInterface,
        "connect",
        lambda self: calls.append(("connect", self.host, self.port)),
    )
    interface = RotatorInterface("first.local", 4533, connect=False)
    assert calls == []
    assert interface.connected is False

    interface.set_host_port("second.local", 4534, connect=False)
    assert calls == []
    assert (interface.host, interface.port) == ("second.local", 4534)

    interface.set_host_port("third.local", 4535, connect=True)
    assert calls == [("connect", "third.local", 4535)]
