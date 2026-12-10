"""The bandmap as a view over the injected spots store."""

from PyQt6 import QtGui, QtWidgets
import pytest

from not1mm.bandmap import BandMapWindow
from not1mm.lib.spots import Spots


@pytest.fixture(scope="module")
def app():
    instance = QtWidgets.QApplication.instance()
    return instance or QtWidgets.QApplication([])


def _window(store):
    return BandMapWindow(QtGui.QAction("Bandmap", None), store)


def test_a_store_change_only_marks_the_view_dirty(app):
    store = Spots()
    window = _window(store)
    try:
        assert window.dirty is False
        store.addspot({"callsign": "DL1ABC", "freq": 14020.0, "comment": "CW"})
        assert window.dirty is True
    finally:
        window.update_timer.stop()


def test_the_refresh_timer_skips_a_clean_view(app, monkeypatch):
    store = Spots()
    window = _window(store)
    calls = []
    monkeypatch.setattr(window, "update_stations", lambda: calls.append(True))
    try:
        window.update_station_timer()
        assert calls == []

        window.mark_dirty()
        window.update_station_timer()
        assert calls == [True]
    finally:
        window.update_timer.stop()
