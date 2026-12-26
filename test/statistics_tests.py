"""Statistics window: per-band totals, mode columns, ratios and style."""

from types import SimpleNamespace

import pytest
from PyQt6 import QtGui, QtWidgets
from PyQt6.QtGui import QColor

from not1mm.lib import catppuccin, theme
from not1mm.statistics import StatsWindow


@pytest.fixture(scope="module")
def app():
    instance = QtWidgets.QApplication.instance()
    return instance or QtWidgets.QApplication([])


class FakeDatabase:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.current_contest = 97
        self.calls = []

    def exec_sql_mult(self, query, params=()):
        self.calls.append((query, params))
        return list(self.rows)


class FakeContest:
    def __init__(self, mode="BOTH", slots=(1, 2, 3)):
        self.Mode = mode
        self._slots = tuple(slots)

    def multiplier_slots(self):
        return tuple(
            (slot, f"Mult{slot}", f"Key{slot}", ("Band",)) for slot in self._slots
        )


def _window(rows=(), contest=None, settings=None, database=None):
    database = database or FakeDatabase(rows)
    settings = {"ModeCategory": "MIXED"} if settings is None else settings
    parent = SimpleNamespace(
        database=database,
        contest=contest or FakeContest(),
        contest_settings=settings,
    )
    window = StatsWindow(QtGui.QAction("Stats", None), parent)
    window.setActive(True)
    return window, database, parent


def _headers(window):
    table = window.tableWidget
    return [
        table.horizontalHeaderItem(column).text()
        for column in range(table.columnCount())
    ]


def _row(window, row):
    table = window.tableWidget
    return [table.item(row, column).text() for column in range(table.columnCount())]


def test_statistics_query_uses_normalized_modes_and_order(app):
    window, database, _parent = _window()
    window.get_run_and_total_qs()
    query, params = database.calls[-1]
    assert params == (97,)
    assert "Mode = 'CW'" in query
    assert "Mode IN ('SSB', 'AM', 'FM')" in query
    assert "Mode IN ('RTTY', 'FT8', 'FT4', 'PSK', 'DIGI')" in query
    assert "group by band order by band desc" in query.lower()


def test_band_rows_dup_and_total_row(app):
    rows = [
        {
            "Band": 28.0,
            "QSO": 10,
            "All_QSO": 12,
            "Points": 30,
            "CW": 6,
            "PH": 4,
            "DG": 0,
            "M1": 2,
            "M2": 1,
            "M3": 0,
        },
        {
            "Band": 14.0,
            "QSO": 4,
            "All_QSO": 4,
            "Points": 8,
            "CW": 2,
            "PH": 1,
            "DG": 1,
            "M1": 1,
            "M2": 0,
            "M3": 0,
        },
    ]
    window, _database, _parent = _window(rows)
    window.get_run_and_total_qs()
    assert _headers(window) == [
        "Band",
        "QSO",
        "+Dp",
        "CW",
        "PH",
        "Pts",
        "P/Q",
        "M1",
        "M2",
        "M3",
        "Q/M",
    ]
    assert _row(window, 0) == [
        "10m",
        "10",
        "2",
        "6",
        "4",
        "30",
        "3.0",
        "2",
        "1",
        "0",
        "3.3",
    ]
    assert _row(window, 1) == [
        "20m",
        "4",
        "0",
        "2",
        "1",
        "8",
        "2.0",
        "1",
        "0",
        "0",
        "4.0",
    ]
    assert _row(window, 2) == [
        "",
        "14",
        "2",
        "8",
        "5",
        "38",
        "2.7",
        "3",
        "1",
        "0",
        "3.5",
    ]


def test_pq_and_qm_are_zero_safe(app):
    rows = [
        {
            "Band": 14.0,
            "QSO": 0,
            "All_QSO": 1,
            "Points": 0,
            "CW": 0,
            "PH": 0,
            "DG": 0,
            "M1": 0,
            "M2": 0,
            "M3": 0,
        }
    ]
    window, _database, _parent = _window(rows)
    window.get_run_and_total_qs()
    assert _row(window, 0)[2:] == [
        "1",
        "0",
        "0",
        "0",
        "-",
        "0",
        "0",
        "0",
        "-",
    ]
    assert _row(window, 1)[2:] == [
        "1",
        "0",
        "0",
        "0",
        "-",
        "0",
        "0",
        "0",
        "-",
    ]


@pytest.mark.parametrize(
    "category,contest_mode,expected_modes",
    [
        ("MIXED", "BOTH", ["CW", "PH"]),
        ("BOTH", "BOTH", ["CW", "PH"]),
        ("CW", "BOTH", ["CW"]),
        ("PHONE", "BOTH", ["PH"]),
        ("RTTY", "RTTY", ["DG"]),
        ("DIGITAL", "DIGITAL", ["DG"]),
        ("", "BOTH", ["CW", "PH"]),
        ("", "CW", ["CW"]),
        ("", "SSB", ["PH"]),
        ("", "RTTY", ["DG"]),
    ],
)
def test_mode_columns_follow_edit_contest_selection(
    app, category, contest_mode, expected_modes
):
    window, _database, _parent = _window(
        contest=FakeContest(mode=contest_mode),
        settings={"ModeCategory": category},
    )
    window.get_run_and_total_qs()
    headers = _headers(window)
    assert [header for header in headers if header in ("CW", "PH", "DG")] == (
        expected_modes
    )


@pytest.mark.parametrize(
    "slots,expected_mult_columns",
    [
        ((), []),
        ((1,), ["M1"]),
        ((1, 2), ["M1", "M2"]),
        ((1, 2, 3), ["M1", "M2", "M3"]),
    ],
)
def test_multiplier_columns_follow_declared_slots(app, slots, expected_mult_columns):
    window, _database, _parent = _window(contest=FakeContest(slots=slots))
    window.get_run_and_total_qs()
    headers = _headers(window)
    assert [
        header for header in headers if header.startswith("M") and header != "M"
    ] == (expected_mult_columns)
    assert headers[-1] == "Q/M"


def test_empty_log_still_has_total_row(app):
    window, _database, _parent = _window([])
    window.get_run_and_total_qs()
    table = window.tableWidget
    assert table.rowCount() == 1
    assert table.item(0, 0).text() == ""
    assert table.item(0, 1).text() == "0"
    assert table.item(0, 6).text() == "-"


def test_multiplier_window_style_and_dark_mode_refresh(app, monkeypatch):
    dark = [False]
    monkeypatch.setattr("not1mm.statistics.theme.is_it_dark", lambda: dark[0])
    rows = [
        {
            "Band": 14.0,
            "QSO": 1,
            "All_QSO": 1,
            "Points": 2,
            "CW": 1,
            "PH": 0,
            "DG": 0,
            "M1": 1,
            "M2": 0,
            "M3": 0,
        }
    ]
    window, database, parent = _window(rows)
    window.get_run_and_total_qs()
    table = window.tableWidget
    assert table.styleSheet() == theme.COMPACT_TABLE_STYLE
    assert table.verticalHeader().isHidden() is True
    assert table.item(0, 0).background().color() == QColor(catppuccin.L_SURFACE0)
    assert table.item(0, 1).background().color() == QColor(catppuccin.L_MANTLE)
    assert table.item(1, 0).background().color() == QColor(catppuccin.L_CRUST)

    dark[0] = True
    window.msg_from_main({"cmd": "DARKMODE", "state": True})
    assert len(database.calls) == 2
    assert table.item(0, 0).background().color() == QColor(catppuccin.SURFACE0)
    assert table.item(1, 0).background().color() == QColor(catppuccin.CRUST)

    new_database = FakeDatabase(rows)
    parent.database = new_database
    window.msg_from_main({"cmd": "NEWDB"})
    assert len(new_database.calls) == 1
