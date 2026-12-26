import datetime
import logging
from decimal import Decimal

from PyQt6 import QtWidgets
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QBrush
from PyQt6.QtWidgets import QDockWidget, QTableWidgetItem

from not1mm import fsutils
from not1mm.lib import theme
from not1mm.lib.ham_utility import khz2banddef
from not1mm.lib.i18n import load_ui
from not1mm.lib.modes import MODE_GROUPS, valid_mode_groups
from not1mm.lib.preferences import Preferences

logger = logging.getLogger(__name__)


def _mode_condition(group: str) -> str:
    """SQL predicate for one of the stored internal mode groups."""
    modes = MODE_GROUPS[group]
    if len(modes) == 1:
        return f"Mode = '{modes[0]}'"
    values = ", ".join(f"'{mode}'" for mode in modes)
    return f"Mode IN ({values})"


def _statistics_query() -> str:
    """One query per band, with the mode counts derived from lib.modes."""
    return (
        "select Band, "
        "count(*) filter (where Points > 0 or IsMultiplier1 > 0 or "
        "IsMultiplier2 > 0 or IsMultiplier3 > 0) as QSO, "
        "count(*) as All_QSO, "
        f"count(*) filter (where {_mode_condition('CW')}) as CW, "
        f"count(*) filter (where {_mode_condition('PH')}) as PH, "
        f"count(*) filter (where {_mode_condition('DG')}) as DG, "
        "sum(Points) as Points, "
        "count(*) filter (where IsMultiplier1 > 0) as M1, "
        "count(*) filter (where IsMultiplier2 > 0) as M2, "
        "count(*) filter (where IsMultiplier3 > 0) as M3 "
        "from DXLOG where ContestNR = ? group by Band order by Band desc;"
    )


def _band_name(value) -> str:
    """The ADIF band name for a stored DXLOG.Band MHz value."""
    try:
        mhz = float(value)
    except (TypeError, ValueError):
        return str(value)
    if mhz:
        band = khz2banddef(Decimal(str(mhz)) * 1000)
        if band is not None:
            return band.name
        return f"{mhz:g}m"
    return "unknown"


def _value(row: dict, key: str) -> int:
    try:
        return int(row.get(key) or 0)
    except (TypeError, ValueError):
        return 0


def _ratio(numerator: int, denominator: int) -> str:
    """P/Q and Q/M, computed in Python so zero denominators stay safe."""
    if not denominator:
        return "-"
    return f"{numerator / denominator:.1f}"


class StatsWindow(QDockWidget):
    """The stats window. Shows something important."""

    message = pyqtSignal(dict)
    pref = {}  # noqa: RUF012
    poll_time = datetime.datetime.now(datetime.UTC) + datetime.timedelta(
        milliseconds=1000
    )
    statisticswindow_closed = pyqtSignal()

    def __init__(self, action, main_window=None):
        super().__init__()
        self.action = action
        self.main_window = main_window
        self.active: bool = False
        self.load_pref()
        self.database = getattr(main_window, "database", None)
        load_ui(self, fsutils.APP_DATA_PATH / "statistics.ui")
        table = self.tableWidget
        table.setStyleSheet(theme.COMPACT_TABLE_STYLE)
        table.verticalHeader().setMinimumSectionSize(0)
        table.horizontalHeader().setMinimumSectionSize(0)
        table.verticalHeader().setVisible(False)
        table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.NoSelection)
        table.setAlternatingRowColors(False)

    def _database(self):
        """The parent window's database, which can change on NEWDB."""
        database = getattr(self.main_window, "database", None)
        if database is not None:
            self.database = database
        return getattr(self, "database", None)

    def _contest(self):
        return getattr(self.main_window, "contest", None)

    def _contest_settings(self):
        return getattr(self.main_window, "contest_settings", None) or {}

    def msg_from_main(self, packet):
        """Process messages from the main window."""
        cmd = packet.get("cmd", "")
        if cmd == "NEWDB":
            self.load_pref()
            self.database = getattr(self.main_window, "database", self.database)
            if self.active:
                self.get_run_and_total_qs()
            return
        if self.active is False:
            return
        if cmd in ("CONTACTCHANGED", "UPDATELOG", "DELETE", "DELETED", "DARKMODE"):
            self.get_run_and_total_qs()

    def setActive(self, mode: bool) -> None:
        self.active: bool = bool(mode)

    def load_pref(self) -> None:
        """Load preference file to get current db filename and sets the initial darkmode state."""
        self.pref = Preferences.data()

    def _put_cell(
        self, table, row: int, col: int, value, background, align_center: bool = True
    ) -> None:
        item = QTableWidgetItem(str(value))
        if align_center:
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item.setBackground(QBrush(background))
        table.setItem(row, col, item)

    def get_run_and_total_qs(self):
        """Rebuild the per-band statistics table from the contest log."""
        if self.active is False:
            return
        database = self._database()
        if database is None:
            return
        contest_nr = getattr(database, "current_contest", 0)
        rows = database.exec_sql_mult(_statistics_query(), (contest_nr,)) or []

        contest = self._contest()
        mode_groups = valid_mode_groups(contest, self._contest_settings())
        mult_slots = (
            tuple(
                slot for slot, *_rest in contest.multiplier_slots() if slot in (1, 2, 3)
            )
            if contest is not None
            else ()
        )
        mult_columns = [f"M{slot}" for slot in mult_slots]
        labels = (
            ["Band", "QSO", "+Dp"]
            + list(mode_groups)
            + ["Pts", "P/Q"]
            + mult_columns
            + ["Q/M"]
        )

        table = self.tableWidget
        table.clear()
        table.setColumnCount(len(labels))
        table.setHorizontalHeaderLabels(labels)
        table.setRowCount(len(rows) + 1)
        header_bg, cell_bg, total_bg = theme.table_palette_colors()

        total_qso = 0
        total_dup = 0
        total_points = 0
        total_modes = {group: 0 for group in mode_groups}
        total_mults = {slot: 0 for slot in mult_slots}
        total_mult_count = 0

        for row_index, row in enumerate(rows):
            qso = _value(row, "QSO")
            all_qso = _value(row, "All_QSO")
            points = _value(row, "Points")
            duplicates = all_qso - qso
            mult_count = _value(row, "M1") + _value(row, "M2") + _value(row, "M3")
            values = {
                "Band": _band_name(row.get("Band", "")),
                "QSO": qso,
                "+Dp": duplicates,
                "Pts": points,
                "P/Q": _ratio(points, qso),
                "Q/M": _ratio(qso, mult_count),
            }
            for group in mode_groups:
                values[group] = _value(row, group)
            for slot in mult_slots:
                values[f"M{slot}"] = _value(row, f"M{slot}")

            for col, label in enumerate(labels):
                background = header_bg if col == 0 else cell_bg
                self._put_cell(table, row_index, col, values[label], background)

            total_qso += qso
            total_dup += duplicates
            total_points += points
            total_mult_count += mult_count
            for group in mode_groups:
                total_modes[group] += values[group]
            for slot in mult_slots:
                total_mults[slot] += values[f"M{slot}"]

        total_row = len(rows)
        totals = {
            "Band": "",
            "QSO": total_qso,
            "+Dp": total_dup,
            "Pts": total_points,
            "P/Q": _ratio(total_points, total_qso),
            "Q/M": _ratio(total_qso, total_mult_count),
        }
        for group in mode_groups:
            totals[group] = total_modes[group]
        for slot in mult_slots:
            totals[f"M{slot}"] = total_mults[slot]
        for col, label in enumerate(labels):
            self._put_cell(table, total_row, col, totals[label], total_bg)

        table.resizeColumnsToContents()
        table.resizeRowsToContents()

    def closeEvent(self, event) -> None:
        if self.parent().main_window_closing is False:
            self.action.setChecked(False)
        self.statisticswindow_closed.emit()
        event.accept()


if __name__ == "__main__":
    print("This is not a program.\nTry Again.")
