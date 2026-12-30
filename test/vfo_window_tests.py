"""The VFO display widget follows and tunes a selected Radio Vfo."""

import pytest
from PyQt6 import QtGui, QtWidgets
from PyQt6.QtCore import QObject, pyqtSignal

from not1mm.lib.vfo import Vfo
from not1mm.vfo import VfoWindow


@pytest.fixture(scope="module")
def app():
    instance = QtWidgets.QApplication.instance()
    return instance or QtWidgets.QApplication([])


class FakeRadio(QObject):
    vfos_changed = pyqtSignal()
    active_vfo_changed = pyqtSignal(object, object)

    def __init__(self, vfos, active=None):
        super().__init__()
        self.vfos = list(vfos)
        self.active_vfo = (
            active if active is not None else (self.vfos[0] if vfos else None)
        )
        self.tuned = []

    def set_vfo(self, freq, target=None):
        self.tuned.append((freq, target))
        target.update_state(freq=freq)

    def change_active(self, vfo):
        old = self.active_vfo
        self.active_vfo = vfo
        self.active_vfo_changed.emit(old, vfo)


class FakePico:
    def __init__(self, reading=b""):
        self.writes = []
        self.reading = reading

    @property
    def in_waiting(self):
        return len(self.reading)

    def write(self, data):
        self.writes.append(data.decode())

    def read(self, _size):
        reading, self.reading = self.reading, b""
        return reading


def _radio():
    a = Vfo("A", "VFO A")
    b = Vfo("B", "VFO B")
    a.update_state(freq=14030000, mode="CW")
    b.update_state(freq=7035000, mode="LSB")
    return FakeRadio((a, b), a), a, b


def _window(radio):
    return VfoWindow(QtGui.QAction("VFO", None), radio)


def test_window_tracks_active_vfo_and_shows_its_name(app):
    radio, a, _b = _radio()
    window = _window(radio)
    assert window._tracked_vfo is a
    assert window.windowTitle() == "VFO A"
    assert "Window" not in window.windowTitle()
    window.deleteLater()


def test_context_menu_lists_current_and_vfos_and_selects_tracked_one(app):
    radio, a, b = _radio()
    window = _window(radio)
    menu = window._build_vfo_menu()
    actions = menu.actions()
    assert [action.text() for action in actions] == ["Current", "VFO A", "VFO B"]
    assert actions[0].isChecked() is True
    assert actions[1].isChecked() is False
    assert actions[2].isChecked() is False

    actions[2].trigger()
    assert window._tracked_vfo is b
    assert window.windowTitle() == "VFO B"
    assert radio.active_vfo is a

    menu = window._build_vfo_menu()
    actions = menu.actions()
    assert actions[0].isChecked() is False
    assert actions[2].isChecked() is True
    menu.deleteLater()
    window.deleteLater()


def test_current_entry_resumes_following_the_active_vfo(app):
    radio, a, b = _radio()
    window = _window(radio)
    window.track_vfo(b, manual=True)
    assert window._tracked_vfo is b

    window._build_vfo_menu().actions()[0].trigger()
    assert window._manual_tracking is False
    assert window._tracked_vfo is a
    assert window.windowTitle() == "VFO A"

    radio.change_active(b)
    assert window._tracked_vfo is b
    assert window.windowTitle() == "VFO B"
    window.deleteLater()


def test_tracked_frequency_updates_display_and_knob(app):
    radio, a, b = _radio()
    window = _window(radio)
    shown = []
    window.showNumber = shown.append
    window.track_vfo(b, manual=True)
    assert shown[-1] == 7035000

    pico = FakePico()
    window.pico = pico
    b.update_state(freq=7036000)
    assert shown[-1] == 7036000
    assert pico.writes[-1] == "F 7036000\r"


def test_knob_tunes_only_the_tracked_vfo(app):
    radio, a, b = _radio()
    window = _window(radio)
    window.track_vfo(b, manual=True)
    window.pico = FakePico(b"21074000")
    window.getwaiting()
    assert radio.tuned == [("21074000", b)]
    assert b.freq == 21074000
    assert a.freq == 14030000
    assert radio.active_vfo is a
    window.deleteLater()


def test_active_change_is_followed_only_until_user_selects(app):
    radio, a, b = _radio()
    window = _window(radio)
    radio.change_active(b)
    assert window._tracked_vfo is b
    assert window.windowTitle() == "VFO B"

    window.track_vfo(a, manual=True)
    radio.change_active(b)
    assert window._tracked_vfo is a
    assert window.windowTitle() == "VFO A"
    window.deleteLater()


def test_removed_tracked_vfo_falls_back_to_active(app):
    radio, a, b = _radio()
    window = _window(radio)
    window.track_vfo(b, manual=True)
    radio.vfos.remove(b)
    radio.vfos_changed.emit()
    assert window._tracked_vfo is a
    assert window.windowTitle() == "VFO A"
    window.deleteLater()


def test_set_radio_clears_display_until_new_vfos_are_discovered(app):
    first, _a, _b = _radio()
    window = _window(first)
    shown = []
    window.showNumber = shown.append
    window.set_radio(FakeRadio(()))
    assert window._tracked_vfo is None
    assert window.windowTitle() == "VFO"
    assert shown[-1] == 0
    window.deleteLater()


def test_set_radio_rebinds_to_the_new_controller(app):
    first, _a, _b = _radio()
    second_a = Vfo("A", "VFO A")
    second_b = Vfo("B", "VFO B")
    second = FakeRadio((second_a, second_b), second_b)
    window = _window(first)
    window.set_radio(second)
    assert window._tracked_vfo is second_b
    assert window.windowTitle() == "VFO B"
    window.deleteLater()
