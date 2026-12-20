"""Turning a cluster ``DX de`` line into a spot for the spots store."""

from types import SimpleNamespace

import pytest
from PyQt6 import QtGui, QtWidgets
from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QTextCursor

from not1mm.clusterwindow import (
    ClusterWindow,
    parse_cluster_spot,
    parse_spot_href,
    spot_href,
)
from not1mm.lib import theme
from not1mm.lib.spots import SpotLineData, Spots


def test_parse_cluster_spot_reads_the_line():
    spot = parse_cluster_spot("DX de K1ABC: 14020.0 DL2XYZ CW 599 1234Z")
    assert spot["spotter"] == "K1ABC"
    assert spot["freq"] == 14020.0
    assert spot["callsign"] == "DL2XYZ"
    assert spot["comment"] == "CW 599"
    assert spot["ts"]


def test_parse_cluster_spot_leaves_out_the_trailing_time():
    spot = parse_cluster_spot("DX de K1ABC: 14020.0 DL2XYZ 1234Z")
    assert spot["comment"] == ""


def test_parse_cluster_spot_rejects_a_bad_frequency():
    assert parse_cluster_spot("DX de K1ABC: notafreq DL2XYZ CW 1234Z") is None


def test_parse_cluster_spot_rejects_a_short_line():
    assert parse_cluster_spot("DX de K1ABC:") is None


def test_spot_href_round_trips_through_a_qurl():
    href = spot_href({"callsign": "VP2E/W1ABC", "freq": 14020.0})
    assert parse_spot_href(QUrl(href).toString()) == {
        "cmd": "TUNE",
        "freq": 14020.0,
        "spot": "VP2E/W1ABC",
    }


def test_parse_spot_href_rejects_other_links():
    assert parse_spot_href("https://example.com/") is None
    assert parse_spot_href("spot:notafreq:DL2XYZ") is None
    assert parse_spot_href("spot:14020.0:") is None


def test_spot_clicked_emits_tune():
    emitted = []
    window = SimpleNamespace(message=SimpleNamespace(emit=emitted.append))
    ClusterWindow._spot_clicked(window, QUrl("spot:14020.0:DL2XYZ"))
    assert emitted == [{"cmd": "TUNE", "freq": 14020.0, "spot": "DL2XYZ"}]


def test_spot_clicked_ignores_other_links():
    emitted = []
    window = SimpleNamespace(message=SimpleNamespace(emit=emitted.append))
    ClusterWindow._spot_clicked(window, QUrl("https://example.com/"))
    assert emitted == []


@pytest.fixture(scope="module")
def app():
    instance = QtWidgets.QApplication.instance()
    return instance or QtWidgets.QApplication([])


def _window(store):
    return ClusterWindow(QtGui.QAction("Cluster", None), store, dark=True)


def test_level_menu_contains_only_spot_levels(app, monkeypatch):
    window = _window(Spots())
    monkeypatch.setitem(window.pref, "cluster_spots_level", 0)
    saved = []
    monkeypatch.setattr(
        "not1mm.clusterwindow.Preferences.save", lambda: saved.append(True)
    )
    menu = window._build_spot_level_menu()
    labels = [action.text() for action in menu.actions()]
    assert labels == [
        "Show new mults",
        "Show new QSOs",
        "Include dupes",
        "Show all spots",
    ]
    checked = [action.text() for action in menu.actions() if action.isChecked()]
    assert checked == ["Show all spots"]

    action = next(
        action for action in menu.actions() if action.text() == "Show new mults"
    )
    action.trigger()
    assert window.pref["cluster_spots_level"] == 3
    assert saved == [True]


def test_filtered_spot_line_is_still_stored(app, monkeypatch):
    store = Spots()
    window = _window(store)
    monkeypatch.setitem(window.pref, "cluster_spots_level", 3)
    lines = [b"DX de K1ABC: 14020.0 DL2XYZ CW 599 1234Z"]
    window.test_for_data = lambda: bool(lines)
    window.socket = SimpleNamespace(readLine=lambda: lines.pop(0))

    window.cluster_receive()

    assert window.clusterOutput.toPlainText() == ""
    assert [spot["callsign"] for spot in store.getspots()] == ["DL2XYZ"]


def test_level_change_affects_only_new_lines(app, monkeypatch):
    store = Spots()
    window = _window(store)
    monkeypatch.setitem(window.pref, "cluster_spots_level", 3)
    lines = [b"DX de K1ABC: 14020.0 DL2XYZ CW 599 1234Z"]
    window.test_for_data = lambda: bool(lines)
    window.socket = SimpleNamespace(readLine=lambda: lines.pop(0))
    window.cluster_receive()
    assert window.clusterOutput.toPlainText() == ""

    window.pref["cluster_spots_level"] = 0
    lines.append(b"DX de K1ABC: 14025.0 DL3XYZ CW 599 1235Z")
    window.cluster_receive()
    text = window.clusterOutput.toPlainText()
    assert "DL3XYZ" in text
    assert "DL2XYZ" not in text


def test_non_spot_lines_are_always_appended(app, monkeypatch):
    window = _window(Spots())
    monkeypatch.setitem(window.pref, "cluster_spots_level", 3)
    window.append_message("hello")
    assert window.clusterOutput.toPlainText() == "hello"


def test_spot_line_carries_data_and_marks(app, monkeypatch):
    store = Spots()
    window = _window(store)
    monkeypatch.setitem(window.pref, "cluster_spots_level", 0)
    line = "DX de K1ABC: 14020.0 DL2XYZ CW 599 1234Z"
    stored, info = store.ingest(parse_cluster_spot(line))
    message, color, _level = theme.spot_status(stored, window.spot_colors, info=info)
    window.append_message(line, color, title=message, spot=stored)
    window.show()
    app.processEvents()

    block = window.clusterOutput.document().begin()
    assert isinstance(block.userData(), SpotLineData)
    cursor = QTextCursor(block)
    row = window._row_at(window.clusterOutput.cursorRect(cursor).center())
    assert row["callsign"] == "DL2XYZ"

    menu = window._build_spot_level_menu(row)
    labels = [action.text() for action in menu.actions() if action.text()]
    assert labels[0] == "Mark DL2XYZ"
    assert "Delete" not in labels
    assert "Show all spots" in labels
    next(
        action for action in menu.actions() if action.text() == "Mark DL2XYZ"
    ).trigger()
    row = store.get_spot_by_rowid(row["rowid"])
    assert row["IsMarked"] == 1
    window.hide()
