"""The Spot List window: filtered/sorted clickable spots from the store."""

from PyQt6 import QtGui, QtWidgets
from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QTextCursor

import pytest

from not1mm.lib.spots import SpotLineData, Spots, spot_href
from not1mm.spotlistwindow import SpotListWindow


@pytest.fixture(scope="module")
def app():
    instance = QtWidgets.QApplication.instance()
    return instance or QtWidgets.QApplication([])


def _window(store):
    return SpotListWindow(QtGui.QAction("Spot List", None), store, dark=True)


def _store():
    store = Spots()
    store.addspot(
        {
            "callsign": "DL2XYZ",
            "spotter": "K1ABC",
            "freq": 14020.0,
            "band": "20m",
            "mode": "CW",
            "ts": "2026-01-01 12:34:00",
            "comment": "CW 599",
            "Points": 3,
            "bearing": 45,
            "Multiplier1": "DL",
            "IsMultiplier1": 1,
        }
    )
    store.addspot(
        {
            "callsign": "K1ABC2",
            "spotter": "N0AA",
            "freq": 7020.0,
            "band": "40m",
            "mode": "SSB",
            "ts": "2026-01-01 12:35:00",
            "comment": "SSB",
            "Points": 1,
            "bearing": 280,
            "IsMarked": 1,
        }
    )
    return store


def test_renders_clickable_colored_lines(app):
    store = _store()
    window = _window(store)
    window.update_spots()
    text = window.spotListOutput.toPlainText()
    lines = text.splitlines()
    assert len(lines) == 2
    assert lines[0].find("12:35") < lines[0].find("N0AA:")
    assert lines[0].find("N0AA:") < lines[0].find("7020.0")
    assert lines[0].find("7020.0") < lines[0].find("K1ABC2")
    assert "280\u00b0" in lines[0]
    first = lines[1]
    assert first.find("12:34") < first.find("K1ABC:")
    assert first.find("K1ABC:") < first.find("14020.0")
    assert first.find("14020.0") < first.find("CW")
    assert first.find("CW") < first.find("DL2XYZ")
    assert first.find("DL2XYZ") < first.find("3p")
    assert first.find("3p") < first.find("45\u00b0")
    assert first.find("45\u00b0") < first.find("CW 599")
    tooltips = []
    block = window.spotListOutput.document().begin()
    while block.isValid():
        cursor = QTextCursor(block)
        cursor.setPosition(block.position() + 1)
        tooltips.append(cursor.charFormat().toolTip())
        block = block.next()
    assert "New Mult: DL" in tooltips
    assert "Marked" in tooltips

    emitted = []
    window.message.connect(emitted.append)
    row = next(row for row in store.getspots() if row["callsign"] == "DL2XYZ")
    window._spot_clicked(QUrl(spot_href(row)))
    assert emitted == [{"cmd": "TUNE", "freq": 14020.0, "spot": "DL2XYZ"}]


def test_menu_has_levels_and_sort_orders(app, monkeypatch):
    window = _window(_store())
    monkeypatch.setitem(window.settings, "spotlist_spots_level", 0)
    monkeypatch.setitem(window.settings, "spotlist_sort", "frequency")
    saved = []
    monkeypatch.setattr(
        "not1mm.spotlistwindow.Preferences.save", lambda: saved.append(True)
    )
    menu = window._build_context_menu()
    labels = [action.text() for action in menu.actions() if action.text()]
    assert labels == [
        "Show only marked",
        "Show new mults",
        "Show new QSOs",
        "Include dupes",
        "Show all spots",
        "Sort by frequency",
        "Sort by age",
        "Sort by points",
        "Sort by bearing",
    ]
    checked = [action.text() for action in menu.actions() if action.isChecked()]
    assert checked == ["Show all spots", "Sort by frequency"]

    level_action = next(
        action for action in menu.actions() if action.text() == "Show only marked"
    )
    level_action.trigger()
    assert window.settings["spotlist_spots_level"] == 4
    sort_action = next(
        action for action in menu.actions() if action.text() == "Sort by bearing"
    )
    sort_action.trigger()
    assert window.settings["spotlist_sort"] == "bearing"
    assert saved == [True, True]
    assert window.dirty is True


def test_level_filters_the_list(app, monkeypatch):
    window = _window(_store())
    monkeypatch.setitem(window.settings, "spotlist_spots_level", 4)
    window.update_spots()
    text = window.spotListOutput.toPlainText()
    assert "K1ABC" in text
    assert "DL2XYZ" not in text


def test_sort_order_changes_the_list(app, monkeypatch):
    store = _store()
    marked = next(row for row in store.getspots_for_list() if row["IsMarked"])
    store.set_marked(marked["rowid"], marked["callsign"], marked["freq"], False)
    window = _window(store)
    monkeypatch.setitem(window.settings, "spotlist_spots_level", 0)
    monkeypatch.setitem(window.settings, "spotlist_sort", "bearing")
    window.update_spots()
    lines = window.spotListOutput.toPlainText().splitlines()
    assert lines[0].find("DL2XYZ") >= 0
    assert lines[1].find("K1ABC") >= 0


def test_timer_refreshes_only_when_dirty_and_active(app, monkeypatch):
    window = _window(_store())
    window.dirty = False
    calls = []
    monkeypatch.setattr(window, "update_spots", lambda: calls.append(True))
    window.update_timer_tick()
    assert calls == []

    window.dirty = True
    window.active = False
    window.isVisible = lambda: True
    window.update_timer_tick()
    assert calls == []

    window.active = True
    window.update_timer_tick()
    assert calls == [True]


def test_dark_mode_updates_colors_and_marks_dirty(app):
    window = _window(_store())
    window.dirty = False
    window.msg_from_main({"cmd": "DARKMODE", "state": False})
    assert window.dirty is True
    assert window.spot_colors.text.name() == "#000000"


def test_lines_carry_spot_data_and_row_lookup(app):
    store = _store()
    window = _window(store)
    window.update_spots()
    window.show()
    app.processEvents()
    calls = set()
    block = window.spotListOutput.document().begin()
    while block.isValid():
        data = block.userData()
        assert isinstance(data, SpotLineData)
        calls.add(data.spot["callsign"])
        block = block.next()
    assert calls == {"DL2XYZ", "K1ABC2"}

    block = window.spotListOutput.document().begin()
    cursor = QTextCursor(block)
    row = window._row_at(window.spotListOutput.cursorRect(cursor).center())
    assert row["callsign"] == "K1ABC2"
    window.hide()


def test_spot_menu_marks_unmarks_and_deletes(app, monkeypatch):
    store = _store()
    window = _window(store)
    monkeypatch.setitem(window.settings, "spotlist_spots_level", 0)
    row = next(row for row in store.getspots_for_list() if row["callsign"] == "DL2XYZ")
    menu = window._build_context_menu(row)
    labels = [action.text() for action in menu.actions() if action.text()]
    assert labels[:2] == ["Mark DL2XYZ", "Delete DL2XYZ"]
    assert "Show only marked" in labels
    next(
        action for action in menu.actions() if action.text() == "Mark DL2XYZ"
    ).trigger()
    updated = store.get_spot_by_rowid(row["rowid"])
    assert updated["IsMarked"] == 1

    menu = window._build_context_menu(updated)
    labels = [action.text() for action in menu.actions() if action.text()]
    assert labels[:2] == ["Unmark DL2XYZ", "Delete DL2XYZ"]
    next(
        action for action in menu.actions() if action.text() == "Delete DL2XYZ"
    ).trigger()
    assert store.get_spot_by_rowid(row["rowid"]) is None
    assert window.dirty is True


def test_refresh_preserves_scroll_position(app):
    store = Spots()
    for index in range(150):
        store.addspot(
            {
                "callsign": f"DL{index:03d}",
                "freq": 14020.0 + index,
                "band": "20m",
                "mode": "CW",
                "ts": f"2026-01-01 12:{index % 60:02d}:00",
                "comment": "CW",
            }
        )
    window = _window(store)
    window.resize(420, 200)
    window.show()
    app.processEvents()
    window.update_spots()
    app.processEvents()
    bar = window.spotListOutput.verticalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(bar.maximum() // 2)
    saved = bar.value()
    assert saved > 0
    window.mark_dirty()
    window.update_spots()
    app.processEvents()
    assert bar.value() == saved
    window.hide()
