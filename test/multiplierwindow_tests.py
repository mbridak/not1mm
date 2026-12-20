"""Multiplier tracker window: layouts, enumeration, menu and scrolling."""

from types import SimpleNamespace

import pytest
from PyQt6 import QtGui, QtWidgets
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor

from not1mm import fsutils
from not1mm.lib import catppuccin
from not1mm.lib.contest import ContestBase
from not1mm.lib.database import DataBase
from not1mm.multiplierwindow import MultiplierWindow


@pytest.fixture(scope="module")
def app():
    instance = QtWidgets.QApplication.instance()
    return instance or QtWidgets.QApplication([])


class FakeDatabase:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.calls = []

    def fetch_multiplier_presence(self, expression, **kwargs):
        self.calls.append((expression, kwargs))
        return list(self.rows)


class FakeSignal:
    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)

    def emit(self):
        for slot in list(self.slots):
            slot()


class FakeSpots:
    def __init__(self, rows=(), latest=None):
        self.rows = list(rows)
        self.latest = latest
        self.count_calls = []
        self.spot_calls = []
        self.changed = FakeSignal()

    def get_new_mult_spot_counts(self, slot):
        self.count_calls.append(slot)
        return list(self.rows)

    def get_new_mult_spot(self, slot, value, band=None, modes=None):
        self.spot_calls.append((slot, value, band, modes))
        return self.latest


class FakeContest:
    def __init__(
        self, slots, bands=(), mode="BOTH", all_mults=None, contest_settings=None
    ):
        self.slots = tuple(slots)
        self.Bands = bands
        self.Mode = mode
        self._all_mults = all_mults or {}
        self.contest_settings = contest_settings or {}

    def multiplier_slots(self):
        return self.slots

    def mult_sql_for_key(self, key):
        return {
            "CountryPrefix": "CountryPrefix",
            "CQZONE": "ZN",
            "IARUZONE": "MiscText",
        }.get(key, key)

    def mult_sql(self, slot):
        for entry in self.slots:
            if entry[0] == slot:
                return self.mult_sql_for_key(entry[2])
        return "CountryPrefix"

    def all_mults(self, slot):
        return self._all_mults.get(slot)

    def all_mults_for_key(self, key):
        return self._all_mults.get(key)


def _window(contest, database, slot_keys=None, spots=None, radio_state=None):
    return MultiplierWindow(
        QtGui.QAction("Multipliers", None),
        SimpleNamespace(
            contest=contest,
            database=database,
            spots=spots,
            radio_state=radio_state or {},
        ),
        slot_keys=slot_keys,
    )


def _labels(widget):
    return [label.text() for label in widget.findChildren(QtWidgets.QLabel)]


def _label_color(widget, text):
    label = next(
        label for label in widget.findChildren(QtWidgets.QLabel) if label.text() == text
    )
    return "155, 100, 100" if "155, 100, 100" in label.styleSheet() else "unworked"


def test_per_band_layout(app, monkeypatch):
    contest = FakeContest(
        [(1, "Country", "CountryPrefix", ("Band",))],
        bands=(3.5, 14.0),
        mode="CW",
        all_mults={1: ("DL", "K", "JA")},
    )
    database = FakeDatabase(
        [
            {"mult": "DL", "Band": 14.0, "count": 2},
            {"mult": "K", "Band": 3.5, "count": 3},
        ]
    )
    window = _window(contest, database)
    monkeypatch.setitem(window.pref, "tracker_all_mults", True)
    monkeypatch.setattr("not1mm.multiplierwindow.theme.is_it_dark", lambda: False)
    window.setActive(True)
    window.get_log()
    assert window.windowTitle() == "Country: 2"
    table = window.table
    assert table.verticalHeader().isHidden() is True
    assert table.horizontalHeader().isHidden() is False
    headers = [
        table.horizontalHeaderItem(col).text() for col in range(table.columnCount())
    ]
    assert headers == ["Mult", "80m", "20m", "Total"]
    assert table.rowCount() == 4
    assert [table.item(row, 0).text() for row in range(3)] == [
        "DL",
        "JA",
        "K",
    ]
    assert table.item(0, 2).text() == "2"
    assert table.item(0, 1).text() == ""
    assert table.item(0, 3).text() == "1"
    assert table.item(1, 3).text() == ""
    assert table.item(2, 1).text() == "3"
    assert table.item(2, 3).text() == "1"
    name_item = table.item(0, 0)
    assert int(name_item.textAlignment()) & int(Qt.AlignmentFlag.AlignHCenter)
    assert name_item.background().color() == QColor(catppuccin.L_SURFACE0)
    assert table.item(0, 1).background().color() == QColor(catppuccin.L_MANTLE)
    assert table.item(2, 1).background().color() == QColor(155, 100, 100)
    assert table.item(0, 3).background().color() == QColor(catppuccin.L_CRUST)
    assert table.item(2, 3).background().color() == QColor(catppuccin.L_CRUST)
    summary = [table.item(3, col) for col in range(4)]
    assert [item.text() for item in summary] == ["2", "1", "1", "2"]
    for item in summary:
        assert item.background().color() == QColor(catppuccin.L_CRUST)
    expression, kwargs = database.calls[-1]
    assert expression == "CountryPrefix"
    assert kwargs == {
        "by_band": True,
        "by_mode": False,
        "bands": (3.5, 14.0),
        "modes": (),
    }

    monkeypatch.setitem(window.pref, "tracker_all_mults", False)
    window.get_log()
    assert table.rowCount() == 3
    assert [table.item(row, 0).text() for row in range(2)] == [
        "DL",
        "K",
    ]
    assert [table.item(2, col).text() for col in range(4)] == ["2", "1", "1", "2"]


def test_row_totals_and_summary_count_mults_not_qsos(app, monkeypatch):
    contest = FakeContest(
        [(1, "Country", "CountryPrefix", ("Band",))],
        bands=(3.5, 14.0),
        mode="CW",
        all_mults={1: ("DL", "K")},
    )
    database = FakeDatabase(
        [
            {"mult": "DL", "Band": 3.5, "count": 2},
            {"mult": "DL", "Band": 14.0, "count": 5},
            {"mult": "K", "Band": 14.0, "count": 1},
        ]
    )
    window = _window(contest, database)
    monkeypatch.setitem(window.pref, "tracker_all_mults", True)
    monkeypatch.setattr("not1mm.multiplierwindow.theme.is_it_dark", lambda: False)
    window.setActive(True)
    window.get_log()
    table = window.table
    assert [table.item(0, col).text() for col in range(4)] == ["DL", "2", "5", "2"]
    assert [table.item(1, col).text() for col in range(4)] == ["K", "", "1", "1"]
    summary = [table.item(2, col) for col in range(4)]
    assert [item.text() for item in summary] == ["2", "1", "2", "3"]
    for item in summary:
        assert item.background().color() == QColor(catppuccin.L_CRUST)


def test_per_band_honors_band_category_and_current_band(app, monkeypatch):
    contest = FakeContest(
        [(1, "Country", "CountryPrefix", ("Band",))],
        bands=(14.0, 28.0),
        mode="CW",
        all_mults={1: ()},
        contest_settings={"BandCategory": "20m"},
    )
    database = FakeDatabase(
        [
            {"mult": "DL", "Band": 7.0, "count": 1},
            {"mult": "DL", "Band": 14.0, "count": 2},
            {"mult": "K", "Band": 28.0, "count": 3},
        ]
    )
    window = _window(
        contest,
        database,
        radio_state={"band": "40m", "vfoa": 7020000},
    )
    monkeypatch.setitem(window.pref, "tracker_all_mults", False)
    monkeypatch.setitem(window.pref, "tracker_show_spots", False)
    window.setActive(True)
    window.get_log()
    table = window.table
    headers = [
        table.horizontalHeaderItem(col).text() for col in range(table.columnCount())
    ]
    assert headers == ["Mult", "40m", "20m", "Total"]
    assert table.item(0, 0).text() == "DL"
    assert table.item(0, 1).text() == "1"
    assert table.item(0, 2).text() == "2"
    assert table.item(0, 3).text() == "2"
    assert [table.item(1, col).text() for col in range(4)] == ["1", "1", "1", "2"]
    _expression, kwargs = database.calls[-1]
    assert kwargs["bands"] == (7.0, 14.0)


def test_per_band_mode_layout(app, monkeypatch):
    contest = FakeContest(
        [(1, "Exchange", "Exchange", ("Band", "Mode"))],
        bands=(14.0,),
        mode="BOTH",
        all_mults={1: ("A", "B")},
    )
    database = FakeDatabase(
        [
            {"mult": "A", "Band": 14.0, "Mode": "CW", "count": 2},
            {"mult": "B", "Band": 14.0, "Mode": "SSB", "count": 1},
            {"mult": "A", "Band": 14.0, "Mode": "FT8", "count": 5},
        ]
    )
    window = _window(contest, database)
    monkeypatch.setitem(window.pref, "tracker_all_mults", True)
    monkeypatch.setattr("not1mm.multiplierwindow.theme.is_it_dark", lambda: False)
    window.setActive(True)
    window.get_log()
    table = window.table
    headers = [
        table.horizontalHeaderItem(col).text() for col in range(table.columnCount())
    ]
    assert headers == ["Mult", "20m", "Total"]
    assert table.item(0, 0).text() == "A"
    assert table.item(1, 0).text() == "B"
    a_cell = table.cellWidget(0, 1)
    assert _labels(a_cell) == ["2", "PH"]
    assert _label_color(a_cell, "2") == "155, 100, 100"
    assert _label_color(a_cell, "PH") == "unworked"
    b_cell = table.cellWidget(1, 1)
    assert _labels(b_cell) == ["CW", "1"]
    assert _label_color(b_cell, "CW") == "unworked"
    assert _label_color(b_cell, "1") == "155, 100, 100"
    assert table.item(0, 2).text() == "1"
    assert table.item(1, 2).text() == "1"
    summary = table.cellWidget(2, 1)
    assert _labels(summary) == ["1", "1"]
    assert table.item(2, 0).text() == "2"
    assert table.item(2, 2).text() == "2"
    assert table.item(2, 0).background().color() == QColor(catppuccin.L_CRUST)
    assert table.item(2, 2).background().color() == QColor(catppuccin.L_CRUST)
    expression, kwargs = database.calls[-1]
    assert kwargs["by_band"] is True
    assert kwargs["by_mode"] is True
    assert kwargs["bands"] == (14.0,)
    assert set(kwargs["modes"]) == {"CW", "SSB", "AM", "FM"}


def test_mode_intersection_single_mode_uses_per_band_layout(app, monkeypatch):
    contest = FakeContest(
        [(1, "Exchange", "Exchange", ("Band", "Mode"))],
        bands=(14.0,),
        mode="BOTH",
        all_mults={1: ("A", "B")},
        contest_settings={"ModeCategory": "CW"},
    )
    database = FakeDatabase(
        [
            {"mult": "A", "Band": 14.0, "Mode": "CW", "count": 2},
            {"mult": "B", "Band": 14.0, "Mode": "SSB", "count": 1},
        ]
    )
    window = _window(contest, database)
    monkeypatch.setitem(window.pref, "tracker_all_mults", True)
    window.setActive(True)
    window.get_log()
    table = window.table
    headers = [
        table.horizontalHeaderItem(col).text() for col in range(table.columnCount())
    ]
    assert headers == ["Mult", "20m", "Total"]
    assert table.cellWidget(0, 1) is None
    assert table.item(0, 0).text() == "A"
    assert table.item(0, 1).text() == "2"
    assert table.item(0, 2).text() == "1"
    assert table.item(1, 0).text() == "B"
    assert table.item(1, 1).text() == ""
    assert table.item(1, 2).text() == ""
    assert [table.item(2, col).text() for col in range(3)] == ["1", "1", "1"]
    assert window.windowTitle() == "Exchange: 2"
    _, kwargs = database.calls[-1]
    assert kwargs["modes"] == ("CW",)


def test_mode_intersection_two_modes_splits_cells(app, monkeypatch):
    contest = FakeContest(
        [(1, "Exchange", "Exchange", ("Band", "Mode"))],
        bands=(14.0,),
        mode="BOTH",
        all_mults={1: ("A",)},
        contest_settings={"ModeCategory": "MIXED"},
    )
    database = FakeDatabase([{"mult": "A", "Band": 14.0, "Mode": "CW", "count": 1}])
    window = _window(contest, database)
    window.setActive(True)
    window.get_log()
    cell = window.table.cellWidget(0, 1)
    assert _labels(cell) == ["1", "PH"]
    assert window.table.item(0, 2).text() == "1"
    assert _labels(window.table.cellWidget(1, 1)) == ["1", ""]
    assert window.table.item(1, 2).text() == "1"


def test_global_layout_has_no_header_and_five_cells_per_row(app, monkeypatch):
    contest = FakeContest(
        [(1, "Section", "Section", ())],
        mode="CW",
        all_mults={1: ("A", "B", "C", "D", "E", "F")},
    )
    database = FakeDatabase([{"mult": "A", "count": 1}, {"mult": "C", "count": 2}])
    window = _window(contest, database)
    monkeypatch.setitem(window.pref, "tracker_all_mults", True)
    monkeypatch.setattr("not1mm.multiplierwindow.theme.is_it_dark", lambda: False)
    window.setActive(True)
    window.get_log()
    table = window.table
    assert table.verticalHeader().isHidden() is True
    assert table.horizontalHeader().isHidden() is True
    assert table.columnCount() == 5
    assert table.rowCount() == 2
    assert table.item(0, 0).text() == "A"
    assert table.item(0, 1).text() == "B"
    assert table.item(0, 2).text() == "C"
    assert table.item(1, 0).text() == "F"
    assert table.item(0, 0).background().color() == QColor(155, 100, 100)
    assert table.item(0, 1).background().color() == QColor(catppuccin.L_MANTLE)
    assert table.item(0, 2).background().color() == QColor(155, 100, 100)


def test_menu_labels_slots_and_show_all_enabled_state(app, monkeypatch):
    contest = FakeContest(
        [
            (1, "Country", "CountryPrefix", ("Band",)),
            (2, "Exchange", "Exchange", ()),
        ],
        all_mults={1: ("DL", "K"), 2: None},
    )
    database = FakeDatabase()
    window = _window(contest, database)
    monkeypatch.setitem(window.pref, "multiplier_slot", 1)
    monkeypatch.setitem(window.pref, "tracker_scroll_to", True)
    monkeypatch.setitem(window.pref, "tracker_all_mults", True)
    saved = []
    monkeypatch.setattr(
        "not1mm.multiplierwindow.Preferences.save", lambda: saved.append(True)
    )
    menu = window._build_context_menu()
    labels = [action.text() for action in menu.actions() if action.text()]
    assert labels == [
        "Country",
        "Exchange",
        "Show all mults",
        "Show spots",
        "Scroll to current",
    ]
    show_all = next(
        action for action in menu.actions() if action.text() == "Show all mults"
    )
    assert show_all.isEnabled() is True
    scroll = next(
        action for action in menu.actions() if action.text() == "Scroll to current"
    )
    scroll.trigger()
    assert window.pref["tracker_scroll_to"] is False
    show_all.trigger()
    assert window.pref["tracker_all_mults"] is False
    show_spots = next(
        action for action in menu.actions() if action.text() == "Show spots"
    )
    assert show_spots.isEnabled() is True
    show_spots.trigger()
    assert window.pref["tracker_show_spots"] is False
    assert window.pref["multiplier_slot"] == 1

    exchange = next(action for action in menu.actions() if action.text() == "Exchange")
    exchange.trigger()
    assert window.slot == 2
    assert window.windowTitle() == "Exchange: 0"
    assert window.pref["multiplier_slot"] == 2
    menu = window._build_context_menu()
    show_all = next(
        action for action in menu.actions() if action.text() == "Show all mults"
    )
    assert show_all.isEnabled() is False
    assert len(saved) >= 3


def test_scroll_to_mult_and_refresh_messages(app, monkeypatch):
    contest = FakeContest(
        [(1, "Country", "CountryPrefix", ("Band",))],
        bands=(14.0,),
        all_mults={1: ("DL", "K")},
    )
    database = FakeDatabase([{"mult": "K", "Band": 14.0, "count": 1}])
    window = _window(contest, database)
    monkeypatch.setitem(window.pref, "multiplier_slot", 1)
    monkeypatch.setitem(window.pref, "tracker_all_mults", True)
    monkeypatch.setitem(window.pref, "tracker_scroll_to", True)
    window.setActive(True)
    window.isVisible = lambda: True
    window.get_log()
    scrolled = []
    monkeypatch.setattr(
        window.table, "scrollToItem", lambda item: scrolled.append(item)
    )

    window.msg_from_main({"cmd": "SCROLLTOMULT", "mults": {"1": "DL"}})
    assert [item.text() for item in scrolled] == ["DL"]

    scrolled.clear()
    window.pref["tracker_scroll_to"] = False
    window.msg_from_main({"cmd": "SCROLLTOMULT", "mults": {"1": "DL"}})
    assert scrolled == []

    database.rows = [
        {"mult": "K", "Band": 14.0, "count": 1},
        {"mult": "JA", "Band": 14.0, "count": 1},
    ]
    window.msg_from_main({"cmd": "UPDATELOG"})
    values = [
        window.table.item(row, 0).text() for row in range(window.table.rowCount() - 1)
    ]
    assert values == ["DL", "JA", "K"]
    assert window.table.item(window.table.rowCount() - 1, 0).text() == "2"


def test_fixed_dxcc_window_prefers_country_slot_without_slot_menu(app, monkeypatch):
    contest = FakeContest(
        [
            (1, "Exchange", "Exchange", ()),
            (2, "Country", "CountryPrefix", ("Band",)),
            (3, "CQ", "CQZONE", ("Band",)),
        ],
        bands=(14.0,),
        mode="CW",
        all_mults={2: ("DL", "K")},
    )
    database = FakeDatabase([{"mult": "DL", "Band": 14.0, "count": 2}])
    window = _window(contest, database, slot_keys=("CountryPrefix",))
    monkeypatch.setitem(window.pref, "multiplier_slot", 1)
    monkeypatch.setitem(window.pref, "tracker_all_mults", True)
    window.setActive(True)
    window.get_log()
    assert window.slot == 2
    assert window.windowTitle() == "Country: 1"
    expression, kwargs = database.calls[-1]
    assert expression == "CountryPrefix"
    assert kwargs["by_band"] is True
    assert window.pref["multiplier_slot"] == 1
    menu = window._build_context_menu()
    labels = [action.text() for action in menu.actions() if action.text()]
    assert labels == ["Show all mults", "Show spots", "Scroll to current"]
    show_spots = next(
        action for action in menu.actions() if action.text() == "Show spots"
    )
    assert show_spots.isEnabled() is True
    show_all = next(
        action for action in menu.actions() if action.text() == "Show all mults"
    )
    assert show_all.isEnabled() is True


def test_fixed_zone_window_prefers_cq_zone_over_iaru(app, monkeypatch):
    contest = FakeContest(
        [
            (1, "Country", "CountryPrefix", ("Band",)),
            (2, "ITU", "IARUZONE", ("Band",)),
            (3, "CQ", "CQZONE", ("Band",)),
        ],
        bands=(14.0,),
        mode="CW",
        all_mults={3: ("1", "2")},
    )
    database = FakeDatabase([{"mult": "2", "Band": 14.0, "count": 1}])
    window = _window(contest, database, slot_keys=("CQZONE", "IARUZONE"))
    monkeypatch.setitem(window.pref, "multiplier_slot", 1)
    monkeypatch.setitem(window.pref, "tracker_all_mults", True)
    window.setActive(True)
    window.get_log()
    assert window.slot == 3
    assert window.windowTitle() == "CQ: 1"
    expression, _kwargs = database.calls[-1]
    assert expression == "ZN"
    assert window.pref["multiplier_slot"] == 1


def test_fixed_dxcc_window_falls_back_to_generic_country_stats(app, monkeypatch):
    contest = FakeContest(
        [(1, "Exchange", "Exchange", ())],
        bands=(14.0,),
        mode="CW",
        all_mults={"CountryPrefix": ("DL", "K")},
    )
    database = FakeDatabase([{"mult": "DL", "Band": 14.0, "count": 2}])
    spots = FakeSpots(rows=[{"mult": "DL", "band": 14.0, "mode": "CW", "count": 2}])
    window = _window(contest, database, slot_keys=("CountryPrefix",), spots=spots)
    monkeypatch.setitem(window.pref, "multiplier_slot", 1)
    monkeypatch.setitem(window.pref, "tracker_all_mults", True)
    monkeypatch.setitem(window.pref, "tracker_show_spots", True)
    window.isVisible = lambda: True
    window.setActive(True)
    window.get_log()
    assert window.slot is None
    assert window.windowTitle() == "DXCC: 1"
    assert window.table.horizontalHeaderItem(0).text() == "Mult"
    assert window.table.horizontalHeaderItem(1).text() == "20m"
    expression, kwargs = database.calls[-1]
    assert expression == "CountryPrefix"
    assert kwargs["by_band"] is True
    assert kwargs["modes"] == ()
    assert spots.count_calls == []
    menu = window._build_context_menu()
    labels = [action.text() for action in menu.actions() if action.text()]
    assert labels == ["Show all mults", "Show spots", "Scroll to current"]
    show_spots = next(
        action for action in menu.actions() if action.text() == "Show spots"
    )
    assert show_spots.isEnabled() is False

    scrolled = []
    monkeypatch.setattr(
        window.table, "scrollToItem", lambda item: scrolled.append(item)
    )
    window.msg_from_main({"cmd": "SCROLLTOMULT", "mults": {}, "dxcc": "DL"})
    assert [item.text() for item in scrolled] == ["DL"]


def test_fixed_zone_window_falls_back_to_generic_zone_stats(app, monkeypatch):
    contest = FakeContest(
        [(1, "Exchange", "Exchange", ())],
        bands=(14.0,),
        mode="CW",
        all_mults={"CQZONE": ("1", "2")},
    )
    database = FakeDatabase([{"mult": "2", "Band": 14.0, "count": 3}])
    window = _window(contest, database, slot_keys=("CQZONE", "IARUZONE"))
    monkeypatch.setitem(window.pref, "multiplier_slot", 1)
    monkeypatch.setitem(window.pref, "tracker_all_mults", True)
    window.isVisible = lambda: True
    window.setActive(True)
    window.get_log()
    assert window.slot is None
    assert window.windowTitle() == "Zone: 1"
    expression, kwargs = database.calls[-1]
    assert expression == "ZN"
    assert kwargs["by_band"] is True
    menu = window._build_context_menu()
    show_all = next(
        action for action in menu.actions() if action.text() == "Show all mults"
    )
    assert show_all.isEnabled() is True

    scrolled = []
    monkeypatch.setattr(
        window.table, "scrollToItem", lambda item: scrolled.append(item)
    )
    window.msg_from_main({"cmd": "SCROLLTOMULT", "mults": {}, "cq": "2"})
    assert [item.text() for item in scrolled] == ["2"]


def test_per_band_spots_add_counts_rows_without_totals(app, monkeypatch):
    contest = FakeContest(
        [(1, "Country", "CountryPrefix", ("Band",))],
        bands=(3.5, 14.0),
        mode="CW",
        all_mults={1: ("DL", "K")},
    )
    database = FakeDatabase([{"mult": "DL", "Band": 14.0, "count": 2}])
    spots = FakeSpots(
        rows=[
            {"mult": "DL", "band": 14.0, "mode": "CW", "count": 4},
            {"mult": "DL", "band": 3.5, "mode": "CW", "count": 2},
            {"mult": "JA", "band": 14.0, "mode": "CW", "count": 3},
            {"mult": "W", "band": 7.0, "mode": "CW", "count": 5},
        ],
        latest={"freq": 14020.0, "callsign": "JA1AAA"},
    )
    window = _window(contest, database, spots=spots)
    monkeypatch.setitem(window.pref, "tracker_all_mults", False)
    monkeypatch.setitem(window.pref, "tracker_show_spots", True)
    monkeypatch.setattr("not1mm.multiplierwindow.theme.is_it_dark", lambda: False)
    window.isVisible = lambda: True
    window.setActive(True)
    window.get_log()
    table = window.table
    assert spots.count_calls == [1]
    assert window.windowTitle() == "Country: 1"
    assert table.rowCount() == 3
    assert [table.item(row, 0).text() for row in range(2)] == ["DL", "JA"]
    assert table.item(0, 1).text() == "2"
    assert table.item(0, 1).background().color() == QColor(catppuccin.L_GREEN)
    assert table.item(0, 2).text() == "2"
    assert table.item(0, 2).background().color() == QColor(155, 100, 100)
    assert table.item(0, 3).text() == "1"
    assert table.item(1, 1).text() == ""
    assert table.item(1, 2).text() == "3"
    assert table.item(1, 2).background().color() == QColor(catppuccin.L_GREEN)
    assert table.item(1, 3).text() == ""
    assert [table.item(2, col).text() for col in range(4)] == ["1", "", "1", "1"]

    messages = []
    window.message.connect(messages.append)
    table.cellClicked.emit(0, 2)
    assert messages == []
    table.cellClicked.emit(1, 2)
    assert spots.spot_calls[-1] == (1, "JA", 14.0, None)
    assert messages[-1] == {
        "cmd": "TUNE",
        "freq": 14020.0,
        "spot": "JA1AAA",
    }
    table.cellClicked.emit(0, 1)
    assert spots.spot_calls[-1] == (1, "DL", 3.5, None)

    monkeypatch.setitem(window.pref, "tracker_show_spots", False)
    window.get_log()
    assert table.rowCount() == 2
    assert table.item(0, 1).text() == ""


def test_split_mode_spots_show_per_subcell_and_click(app, monkeypatch):
    contest = FakeContest(
        [(1, "Exchange", "Exchange", ("Band", "Mode"))],
        bands=(14.0,),
        mode="BOTH",
        all_mults={1: ("A",)},
    )
    database = FakeDatabase([{"mult": "A", "Band": 14.0, "Mode": "CW", "count": 2}])
    spots = FakeSpots(
        rows=[
            {"mult": "A", "band": 14.0, "mode": "SSB", "count": 2},
            {"mult": "B", "band": 14.0, "mode": "CW", "count": 1},
        ],
        latest={"freq": 21025.0, "callsign": "B1BBB"},
    )
    window = _window(contest, database, spots=spots)
    monkeypatch.setitem(window.pref, "tracker_all_mults", False)
    monkeypatch.setitem(window.pref, "tracker_show_spots", True)
    monkeypatch.setattr("not1mm.multiplierwindow.theme.is_it_dark", lambda: False)
    window.setActive(True)
    window.get_log()
    table = window.table
    assert [table.item(row, 0).text() for row in range(2)] == ["A", "B"]
    a_cell = table.cellWidget(0, 1)
    a_labels = a_cell.findChildren(QtWidgets.QLabel)
    assert [label.text() for label in a_labels] == ["2", "2"]
    assert "155, 100, 100" in a_labels[0].styleSheet()
    assert window._rgb(QColor(catppuccin.L_GREEN)) in a_labels[1].styleSheet()
    b_cell = table.cellWidget(1, 1)
    b_labels = b_cell.findChildren(QtWidgets.QLabel)
    assert [label.text() for label in b_labels] == ["1", "PH"]
    assert window._rgb(QColor(catppuccin.L_GREEN)) in b_labels[0].styleSheet()

    messages = []
    window.message.connect(messages.append)
    b_labels[0]._callback()
    assert spots.spot_calls[-1] == (1, "B", 14.0, ("CW",))
    assert messages[-1] == {
        "cmd": "TUNE",
        "freq": 21025.0,
        "spot": "B1BBB",
    }
    a_labels[1]._callback()
    assert spots.spot_calls[-1] == (1, "A", 14.0, ("SSB", "AM", "FM"))
    assert table.item(2, 0).text() == "1"


def test_spots_changed_refreshes_visible_window(app, monkeypatch):
    contest = FakeContest(
        [(1, "Country", "CountryPrefix", ("Band",))],
        bands=(14.0,),
        mode="CW",
        all_mults={1: ()},
    )
    database = FakeDatabase()
    spots = FakeSpots()
    window = _window(contest, database, spots=spots)
    monkeypatch.setitem(window.pref, "tracker_all_mults", False)
    monkeypatch.setitem(window.pref, "tracker_show_spots", True)
    window.isVisible = lambda: True
    window.setActive(True)
    assert window.update_timer.interval() == 1000
    assert window.dirty is True
    window.update_timer_tick()
    assert spots.count_calls == [1]
    assert window.dirty is False
    spots.rows = [{"mult": "DL", "band": 14.0, "mode": "CW", "count": 1}]
    spots.changed.emit()
    assert window.dirty is True
    assert spots.count_calls == [1]
    window.update_timer_tick()
    assert spots.count_calls == [1, 1]
    assert window.dirty is False
    assert window.table.item(0, 0).text() == "DL"


def test_refresh_preserves_scroll_position(app, monkeypatch):
    contest = FakeContest(
        [(1, "Section", "Section", ())],
        mode="CW",
        all_mults={1: tuple(f"M{index:03d}" for index in range(100))},
    )
    database = FakeDatabase()
    window = _window(contest, database)
    monkeypatch.setitem(window.pref, "tracker_all_mults", True)
    monkeypatch.setitem(window.pref, "tracker_show_spots", False)
    window.table.resize(200, 120)
    window.show()
    app.processEvents()
    window.setActive(True)
    window.get_log()
    app.processEvents()
    bar = window.table.verticalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(bar.maximum() // 2)
    saved = bar.value()
    assert saved > 0
    window.get_log()
    app.processEvents()
    assert bar.value() == saved
    window.hide()


def test_summary_overall_keeps_zero_while_row_total_is_blank(app, monkeypatch):
    contest = FakeContest(
        [(1, "Country", "CountryPrefix", ("Band",))],
        bands=(14.0,),
        mode="CW",
        all_mults={1: ("DL",)},
    )
    window = _window(contest, FakeDatabase())
    monkeypatch.setitem(window.pref, "tracker_all_mults", True)
    monkeypatch.setitem(window.pref, "tracker_show_spots", False)
    window.setActive(True)
    window.get_log()
    table = window.table
    assert table.item(0, 0).text() == "DL"
    assert table.item(0, 2).text() == ""
    assert [table.item(1, col).text() for col in range(3)] == ["", "", "0"]


def _contest_for(key, **attrs):
    contest = object.__new__(ContestBase)
    contest.NumMults = 1
    contest.Multiplier1Name = "Mult"
    contest.MultSqlString = key
    contest.IsMult1Per = 4
    contest.Multiplier2Name = None
    contest.MultSqlString2 = None
    contest.IsMult2Per = None
    contest.Multiplier3Name = None
    contest.MultSqlString3 = None
    contest.IsMult3Per = None
    contest.IsMultPer = 4
    contest.MultWindowType = attrs.get("MultWindowType", "")
    return contest


def test_all_mults_by_type():
    last = _contest_for("LASTLETTER").all_mults(1)
    assert len(last) == 26
    assert {"A", "Z"} <= set(last)
    assert "0" not in last
    cq = _contest_for("CQZONE").all_mults(1)
    assert cq is not None and len(cq) == 40 and cq[0] == "1" and cq[-1] == "40"
    itu = _contest_for("IARUZONE").all_mults(1)
    assert itu is not None and len(itu) == 90 and itu[-1] == "90"
    countries = _contest_for("CountryPrefix").all_mults(1)
    assert countries is not None and len(countries) > 250
    assert {"K", "DL"} <= set(countries)
    sections = _contest_for("Section", MultWindowType="ARRL_RAC_Section").all_mults(1)
    assert sections is not None and len(sections) > 0
    assert all(value == value.upper() for value in sections)
    assert _contest_for("Exchange").all_mults(1) is None
    assert _contest_for("Section").all_mults(1) is None


def test_multiplier_slots_and_worked_mults():
    contest = _contest_for("CountryPrefix")
    contest.NumMults = 2
    contest.Multiplier1Name = "Country"
    contest.IsMult1Per = 1
    contest.Multiplier2Name = None
    contest.MultSqlString2 = "Exchange"
    contest.IsMult2Per = None
    contest.IsMultPer = 4
    slots = contest.multiplier_slots()
    assert slots == (
        (1, "Country", "CountryPrefix", ("Band",)),
        (2, "Exchange", "Exchange", ()),
    )

    seen = []

    class FakeDB:
        def fetch_mult_values(self, expression):
            seen.append(expression)
            return [{"value": "K"}, {"value": "DL"}, {"value": ""}]

    contest.parent = SimpleNamespace(database=FakeDB())
    assert contest.worked_mults(1) == ("DL", "K")
    assert seen == ["CountryPrefix"]


def test_database_multiplier_queries(tmp_path):
    database = DataBase(
        str(tmp_path / "mult.db"), fsutils.APP_DATA_PATH, current_contest=1
    )
    rows = [
        ("2026-01-01 00:00:00", "A1A", "CW", "DL", 14.0, 1),
        ("2026-01-01 00:01:00", "B1B", "SSB", "DL", 14.0, 1),
        ("2026-01-01 00:02:00", "C1C", "CW", "K", 7.0, 1),
        ("2026-01-01 00:03:00", "D1D", "CW", "JA", 14.0, 2),
        ("2026-01-01 00:04:00", "E1E", "CW", "DL", 14.0, 1),
    ]
    for ts, call, mode, prefix, band, contest in rows:
        database.exec_sql_commit(
            "insert into DXLOG (TS, Call, Mode, CountryPrefix, ZN, Band, "
            "ContestNR, Run1Run2) values (?, ?, ?, ?, ?, ?, ?, ?);",
            (ts, call, mode, prefix, 1, band, contest, 0),
        )
    values = {row["value"] for row in database.fetch_mult_values("CountryPrefix")}
    assert values == {"DL", "K"}
    presence = database.fetch_multiplier_presence(
        "CountryPrefix", by_band=True, by_mode=True
    )
    assert {
        (row["mult"], row["Band"], row["Mode"], row["count"]) for row in presence
    } == {
        ("DL", 14.0, "CW", 2),
        ("DL", 14.0, "SSB", 1),
        ("K", 7.0, "CW", 1),
    }
    filtered = database.fetch_multiplier_presence(
        "CountryPrefix", by_band=True, by_mode=True, bands=(14.0,), modes=("CW",)
    )
    assert {
        (row["mult"], row["Band"], row["Mode"], row["count"]) for row in filtered
    } == {("DL", 14.0, "CW", 2)}
