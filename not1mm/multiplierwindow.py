"""
not1mm Contest logger
Email: michael.bridak@gmail.com
GPL V3
Class: MultiplierWindow
Purpose: Dock widget showing worked and possible multipliers for a contest slot.
"""

import logging

from PyQt6 import QtGui, QtWidgets
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import QDockWidget, QMenu

from not1mm import fsutils
from not1mm.lib import catppuccin, theme
from not1mm.lib.ham_utility import (
    BANDS,
    band2banddef,
    get_logged_band,
    parse_band,
)
from not1mm.lib.i18n import load_ui
from not1mm.lib.preferences import Preferences

logger = logging.getLogger(__name__)

UPDATE_INTERVAL = 1000
WORKED_COLOR = QColor(155, 100, 100)
DEFAULT_BAND_MHZ = (1.8, 3.5, 7.0, 14.0, 21.0, 28.0)
MODE_GROUPS = {
    "CW": ("CW",),
    "PH": ("SSB", "AM", "FM"),
    "DG": ("RTTY", "FT8", "FT4", "PSK", "DIGI"),
}
MODE_TO_GROUP = {
    mode: group for group, modes in MODE_GROUPS.items() for mode in modes
}
MODE_ORDER = ("CW", "PH", "DG")
FALLBACK_SLOTS = {
    "CountryPrefix": ("DXCC", ("Band",)),
    "CQZONE": ("Zone", ("Band",)),
    "IARUZONE": ("Zone", ("Band",)),
}
FALLBACK_MESSAGE_KEYS = {
    "CountryPrefix": "dxcc",
    "CQZONE": "cq",
    "IARUZONE": "itu",
}


def _mult_sort_key(value: str):
    text = str(value)
    return (0, int(text), text) if text.isdigit() else (1, 0, text.upper())


def _selected_band_category_mhz(contest):
    """The band MHz selected by the contest's BandCategory, or None for ALL."""
    settings = getattr(contest, "contest_settings", {}) or {}
    token = str(settings.get("BandCategory", "") or "").strip()
    if not token or token.upper() == "ALL":
        return None
    return parse_band(token) or None


def _valid_bands(contest, current_band_mhz=None):
    """Declared bands intersected with the contest selection, plus current."""
    declared = tuple(getattr(contest, "Bands", ()) or ())
    if not declared:
        declared = DEFAULT_BAND_MHZ
    bands = set()
    for value in declared:
        try:
            bands.add(float(value))
        except (TypeError, ValueError):
            continue
    selected = _selected_band_category_mhz(contest)
    if selected is not None:
        bands &= {selected}
    if current_band_mhz:
        bands.add(float(current_band_mhz))
    out = []
    seen = set()
    for band in BANDS:
        if band.band_mhz in bands and band.band_mhz not in seen:
            out.append((band.band_mhz, band.name))
            seen.add(band.band_mhz)
    for mhz in sorted(bands - seen):
        out.append((mhz, f"{mhz:g}m"))
    return tuple(out)


MODE_CATEGORY_GROUPS = {
    "MIXED": ("CW", "PH"),
    "BOTH": ("CW", "PH"),
    "CW": ("CW",),
    "PHONE": ("PH",),
    "SSB": ("PH",),
    "RTTY": ("DG",),
    "DIGITAL": ("DG",),
}


def _groups_from_text(value) -> tuple | None:
    text = str(value or "").strip().upper()
    if not text:
        return None
    groups = MODE_CATEGORY_GROUPS.get(text)
    if groups is None:
        return None
    return tuple(group for group in MODE_ORDER if group in groups)


def _contest_mode_groups(contest) -> tuple:
    """The mode groups the contest itself supports (CW, PH, DG)."""
    return _groups_from_text(getattr(contest, "Mode", "BOTH")) or ("CW", "PH", "DG")


def _valid_mode_groups(contest) -> tuple:
    """The intersection of the contest's and the operator's selected modes."""
    contest_groups = _contest_mode_groups(contest)
    settings = getattr(contest, "contest_settings", {}) or {}
    selected = _groups_from_text(settings.get("ModeCategory", ""))
    if selected is None:
        return contest_groups
    allowed = set(contest_groups) & set(selected)
    return tuple(group for group in MODE_ORDER if group in allowed)


class _ClickableLabel(QtWidgets.QLabel):
    """A label that invokes a callback on a left click."""

    def __init__(self, text, callback=None):
        super().__init__(text)
        self._callback = callback

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._callback:
            self._callback()
            event.accept()
            return
        super().mousePressEvent(event)


class MultiplierWindow(QDockWidget):
    """Show the worked/possible multipliers for one contest multiplier slot."""

    message = pyqtSignal(dict)
    multiplierwindow_closed = pyqtSignal()

    def __init__(self, action, main_window, slot_keys=None):
        """Create a multiplier window.

        With ``slot_keys`` the window prefers the first declared slot whose
        key matches, falls back to a generic per-band view of the first key,
        and omits slot selection from its context menu.  Without it the window
        follows the memoized ``multiplier_slot`` preference.
        """
        super().__init__()
        self.action = action
        self.main_window = main_window
        self.pref = Preferences.data()
        self.slot_keys = tuple(slot_keys) if slot_keys else None
        self.active = False
        self.dirty = True
        load_ui(self, fsutils.APP_DATA_PATH / "multiplierwindow.ui")
        self.setObjectName("multipliers-window")
        self.table = self.multiplierTable
        self.table.verticalHeader().setVisible(False)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.table.cellClicked.connect(self._cell_clicked)
        self._has_summary_row = False
        self._spot_cells = {}
        spots = getattr(main_window, "spots", None)
        if spots is not None and hasattr(spots, "changed"):
            spots.changed.connect(self.mark_dirty)
        self.update_timer = QTimer(self)
        self.update_timer.timeout.connect(self.update_timer_tick)
        self.update_timer.start(UPDATE_INTERVAL)
        self.slot = self._load_slot() if self.slot_keys is None else None
        self._update_title()

    def _load_slot(self) -> int:
        try:
            slot = int(self.pref.get("multiplier_slot", 1))
        except (TypeError, ValueError):
            slot = 1
        return slot if slot in (1, 2, 3) else 1

    def _update_title(self, worked_count: int = 0) -> None:
        slot_info = self._slot_info()
        if slot_info is None:
            if self.slot is None:
                self.setWindowTitle("Multipliers")
            else:
                self.setWindowTitle(f"Multipliers: {self.slot}")
        else:
            self.setWindowTitle(f"{slot_info[1]}: {worked_count}")

    def setActive(self, mode: bool) -> None:
        self.active = bool(mode)

    def toggle_visibility(self, *_args) -> None:
        """Show or hide the window according to its action."""
        self.pref["multiplierwindow"] = self.action.isChecked()
        Preferences.save()
        if self.action.isChecked():
            self.show()
            self.setActive(True)
            self.get_log()
        else:
            self.hide()
            self.setActive(False)

    def _contest(self):
        return getattr(self.main_window, "contest", None)

    def _database(self):
        return getattr(self.main_window, "database", None)

    def _slot_info(self):
        contest = self._contest()
        if contest is None:
            return None
        slots = contest.multiplier_slots()
        if self.slot_keys is not None:
            for key in self.slot_keys:
                for entry in slots:
                    if entry[2] == key:
                        self.slot = entry[0]
                        return entry
            fallback = FALLBACK_SLOTS.get(self.slot_keys[0])
            if fallback is None:
                return None
            name, per = fallback
            self.slot = None
            return (None, name, self.slot_keys[0], per)
        for entry in slots:
            if entry[0] == self.slot:
                return entry
        return None

    @staticmethod
    def _slot_expression(contest, slot_info):
        slot, _name, key, _per = slot_info
        if slot is None:
            return contest.mult_sql_for_key(key)
        return contest.mult_sql(slot)

    @staticmethod
    def _slot_universe(contest, slot_info):
        slot, _name, key, _per = slot_info
        if slot is None:
            return contest.all_mults_for_key(key)
        return contest.all_mults(slot)

    def _spots(self):
        return getattr(self.main_window, "spots", None)

    def _current_band_mhz(self):
        radio = getattr(self.main_window, "radio_state", None) or {}
        band_name = radio.get("band")
        if band_name:
            band = band2banddef(str(band_name))
            if band is not None:
                return band.band_mhz
        raw = radio.get("vfoa", 0)
        try:
            mhz = float(get_logged_band(str(raw)))
        except (TypeError, ValueError):
            return None
        return mhz or None

    def _supports_spots(self, slot_info=None) -> bool:
        if slot_info is None:
            slot_info = self._slot_info()
        return slot_info is not None and slot_info[0] in (1, 2, 3)

    def mark_dirty(self) -> None:
        self.dirty = True

    def update_timer_tick(self) -> None:
        if not self.dirty:
            return
        if not self.active or not self.isVisible():
            return
        self.get_log()

    def _tune_to_spot(self, value, band_mhz, modes=None) -> None:
        slot_info = self._slot_info()
        if slot_info is None or not self._supports_spots(slot_info):
            return
        spots = self._spots()
        if spots is None or not hasattr(spots, "get_new_mult_spot"):
            return
        spot = spots.get_new_mult_spot(
            slot_info[0], value, band=band_mhz, modes=modes
        )
        if not spot:
            return
        self.message.emit(
            {
                "cmd": "TUNE",
                "freq": spot.get("freq"),
                "spot": spot.get("callsign", ""),
            }
        )

    def _cell_clicked(self, row: int, column: int) -> None:
        target = self._spot_cells.get((row, column))
        if target is not None:
            self._tune_to_spot(*target)

    @staticmethod
    def _palette_colors() -> tuple[QColor, QColor, QColor]:
        """Header, normal cell, and total-column backgrounds for the theme."""
        if theme.is_it_dark():
            return (
                QColor(catppuccin.SURFACE0),
                QColor(catppuccin.MANTLE),
                QColor(catppuccin.CRUST),
            )
        return (
            QColor(catppuccin.L_SURFACE0),
            QColor(catppuccin.L_MANTLE),
            QColor(catppuccin.L_CRUST),
        )

    @staticmethod
    def _rgb(color: QColor) -> str:
        return f"rgb({color.red()}, {color.green()}, {color.blue()})"

    def _color_item(self, item, worked: bool, background: QColor) -> None:
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item.setBackground(QBrush(WORKED_COLOR if worked else background))

    def _mode_cell(
        self,
        groups,
        counts: dict,
        background: QColor,
        highlight_worked: bool = True,
        zero_as_group: bool = True,
        spot_counts: dict | None = None,
        spot_color: QColor | None = None,
        spot_targets: dict | None = None,
    ):
        spot_counts = spot_counts or {}
        spot_targets = spot_targets or {}
        widget = QtWidgets.QWidget()
        widget.setStyleSheet(f"background-color: {self._rgb(background)};")
        layout = QtWidgets.QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)
        for group in groups:
            count = counts.get(group, 0)
            spot_count = 0 if count else spot_counts.get(group, 0)
            if count:
                text = str(count)
            elif spot_count:
                text = str(spot_count)
            else:
                text = group if zero_as_group else ""
            callback = None
            if spot_count and group in spot_targets:
                target = spot_targets[group]
                callback = lambda target=target: self._tune_to_spot(*target)
            label = _ClickableLabel(text, callback)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            if count and highlight_worked:
                label.setStyleSheet(
                    f"background-color: {self._rgb(WORKED_COLOR)}; "
                    "color: white; padding: 1px;"
                )
            elif spot_count and spot_color is not None:
                label.setStyleSheet(
                    f"background-color: {self._rgb(spot_color)}; padding: 1px;"
                )
            else:
                label.setStyleSheet(
                    f"background-color: {self._rgb(background)}; padding: 1px;"
                )
            layout.addWidget(label)
        return widget

    def get_log(self) -> None:
        """Rebuild the multiplier table from the current log."""
        if not self.active:
            return
        self.dirty = False
        self._populate()

    def _populate(self) -> None:
        """Rebuild the table for the active contest multiplier slot.

        Counts come from the database grouped by the slot's multiplier
        expression and the dimensions it is counted per (``Band``, ``Mode``,
        or both).  Mode groups are the intersection of the contest's declared
        modes and the operator's selected contest modes; a mode-split slot
        with only one valid mode uses the per-band layout.  Global slots have
        no header and lay out five multiplier cells per row.  When ``Show all
        mults`` is on and the slot has a finite universe, unworked values are
        added with zero counts.  New-mult spots fill empty cells and may add
        rows, but never affect the worked-only totals or distinct count.
        """
        # Remember scroll offsets, then reset the table and transient state.
        table = self.table
        vertical_scroll = table.verticalScrollBar().value()
        horizontal_scroll = table.horizontalScrollBar().value()
        old_column_count = table.columnCount()
        for row in range(table.rowCount()):
            for column in range(table.columnCount()):
                widget = table.cellWidget(row, column)
                if widget is not None:
                    table.setCellWidget(row, column, None)
                    widget.deleteLater()
        table.clearContents()
        self._has_summary_row = False
        self._spot_cells = {}

        # Resolve the active slot, data sources, and multiplier expression.
        contest = self._contest()
        database = self._database()
        if contest is None or database is None:
            return
        slot_info = self._slot_info()
        if slot_info is None:
            return
        _slot, _name, _key, per = slot_info
        spots = self._spots()
        spots_enabled = (
            bool(self.pref.get("tracker_show_spots", True))
            and self._supports_spots(slot_info)
            and spots is not None
            and hasattr(spots, "get_new_mult_spot_counts")
        )
        expression = self._slot_expression(contest, slot_info)
        if expression is None:
            return

        # Work out the table dimensions and database query filters.
        by_band = "Band" in per
        by_mode = "Mode" in per
        bands = _valid_bands(contest, self._current_band_mhz()) if by_band else ()
        band_lookup = {float(mhz): band_name for mhz, band_name in bands}
        groups = _valid_mode_groups(contest) if by_mode else ()
        if by_mode and not groups:
            self._update_title(0)
            return
        split_mode = by_mode and len(groups) > 1
        mode_values = (
            tuple(mode for group in groups for mode in MODE_GROUPS.get(group, ()))
            if by_mode
            else ()
        )
        declared_bands = tuple(getattr(contest, "Bands", ()) or ())
        query_bands = (
            tuple(mhz for mhz, _name in bands) if by_band and declared_bands else ()
        )
        rows = database.fetch_multiplier_presence(
            expression,
            by_band=by_band,
            by_mode=by_mode,
            bands=query_bands,
            modes=mode_values,
        )

        # Fetch and aggregate worked QSO counts into per-layout buckets.
        worked_values = set()
        band_counts = {}
        band_mode_counts = {}
        mode_counts = {}
        global_counts = {}
        for row in rows:
            value = row.get("mult")
            if value is None or value == "":
                continue
            try:
                count = int(row.get("count") or 0)
            except (TypeError, ValueError):
                count = 0
            if count <= 0:
                continue
            value = str(value)
            if by_band:
                try:
                    band_name = band_lookup.get(float(row.get("Band")))
                except (TypeError, ValueError):
                    band_name = None
                if band_name is None:
                    continue
                if by_mode:
                    group = MODE_TO_GROUP.get(str(row.get("Mode") or "").upper())
                    if group in groups:
                        worked_values.add(value)
                        key = (value, band_name)
                        if split_mode:
                            group_key = (value, band_name, group)
                            band_mode_counts[group_key] = (
                                band_mode_counts.get(group_key, 0) + count
                            )
                        else:
                            band_counts[key] = band_counts.get(key, 0) + count
                else:
                    worked_values.add(value)
                    key = (value, band_name)
                    band_counts[key] = band_counts.get(key, 0) + count
            elif by_mode:
                group = MODE_TO_GROUP.get(str(row.get("Mode") or "").upper())
                if group in groups:
                    worked_values.add(value)
                    key = (value, group)
                    mode_counts[key] = mode_counts.get(key, 0) + count
            else:
                worked_values.add(value)
                global_counts[value] = global_counts.get(value, 0) + count

        # Fetch and aggregate new-mult spot counts for unworked cells.
        spot_band_counts = {}
        spot_band_mode_counts = {}
        spot_mode_counts = {}
        spot_global_counts = {}
        spot_values = set()
        if spots_enabled:
            for row in spots.get_new_mult_spot_counts(slot_info[0]):
                value = row.get("mult")
                if value is None or value == "":
                    continue
                try:
                    count = int(row.get("count") or 0)
                except (TypeError, ValueError):
                    count = 0
                if count <= 0:
                    continue
                value = str(value)
                if by_band:
                    try:
                        band_mhz = float(row.get("band"))
                    except (TypeError, ValueError):
                        continue
                    band_name = band_lookup.get(band_mhz)
                    if band_name is None:
                        continue
                    if by_mode:
                        group = MODE_TO_GROUP.get(
                            str(row.get("mode") or "").upper()
                        )
                        if group not in groups:
                            continue
                        if split_mode:
                            key = (value, band_name, group)
                            spot_band_mode_counts[key] = (
                                spot_band_mode_counts.get(key, 0) + count
                            )
                        else:
                            key = (value, band_name)
                            spot_band_counts[key] = (
                                spot_band_counts.get(key, 0) + count
                            )
                    else:
                        key = (value, band_name)
                        spot_band_counts[key] = (
                            spot_band_counts.get(key, 0) + count
                        )
                elif by_mode:
                    group = MODE_TO_GROUP.get(str(row.get("mode") or "").upper())
                    if group not in groups:
                        continue
                    key = (value, group)
                    spot_mode_counts[key] = spot_mode_counts.get(key, 0) + count
                else:
                    spot_global_counts[value] = (
                        spot_global_counts.get(value, 0) + count
                    )
                spot_values.add(value)

        # Worked-only totals for row totals and the bottom summary row.
        row_mult_totals = {}
        band_mult_totals = {}
        band_mode_totals = {}
        mode_mult_totals = {}
        if by_band and by_mode and split_mode:
            for value, band_name, group in band_mode_counts:
                row_mult_totals[value] = row_mult_totals.get(value, 0) + 1
                key = (band_name, group)
                band_mode_totals[key] = band_mode_totals.get(key, 0) + 1
        elif by_band:
            for value, band_name in band_counts:
                row_mult_totals[value] = row_mult_totals.get(value, 0) + 1
                band_mult_totals[band_name] = band_mult_totals.get(band_name, 0) + 1
        elif by_mode:
            for value, group in mode_counts:
                row_mult_totals[value] = row_mult_totals.get(value, 0) + 1
                mode_mult_totals[group] = mode_mult_totals.get(group, 0) + 1
        overall_total = sum(row_mult_totals.values())

        # Choose displayed values: worked, optional universe, and spot-only rows.
        self._update_title(len(rows))
        show_all = bool(self.pref.get("tracker_all_mults", True))
        values = set(worked_values)
        if show_all:
            universe = self._slot_universe(contest, slot_info)
            if universe is not None:
                values.update(str(value) for value in universe if value not in (None, ""))
        if spots_enabled:
            values.update(spot_values)
        sorted_values = sorted(values, key=_mult_sort_key)

        # Resolve colors and click-filter settings shared by the renderers.
        header_bg, cell_bg, total_bg = self._palette_colors()
        spot_color = theme.get_spot_colors(theme.is_it_dark()).mult1
        mode_filter = (
            MODE_GROUPS.get(groups[0], ())
            if by_band and by_mode and not split_mode
            else None
        )

        if not by_band and not by_mode:
            # Render the headerless global grid, five multiplier cells per row.
            table.horizontalHeader().setVisible(False)
            table.setColumnCount(5)
            table.setRowCount((len(sorted_values) + 4) // 5)
            for index, value in enumerate(sorted_values):
                row, column = divmod(index, 5)
                item = QtWidgets.QTableWidgetItem(value)
                worked = value in worked_values
                spot_count = 0 if worked else spot_global_counts.get(value, 0)
                if worked:
                    self._color_item(item, True, cell_bg)
                    item.setToolTip(f"{global_counts.get(value, 0)} QSO(s)")
                elif spot_count:
                    self._color_item(item, False, spot_color)
                    item.setToolTip(f"{spot_count} spot(s)")
                    self._spot_cells[(row, column)] = (value, None, None)
                else:
                    self._color_item(item, False, cell_bg)
                    item.setToolTip(f"{global_counts.get(value, 0)} QSO(s)")
                table.setItem(row, column, item)
        else:
            # Render the headed per-band/mode table with a summary row.
            self._has_summary_row = True
            table.horizontalHeader().setVisible(True)
            if by_band:
                labels = ["Mult"] + [band_name for _mhz, band_name in bands] + ["Total"]
            else:
                labels = ["Mult"] + list(groups) + ["Total"]
            table.setColumnCount(len(labels))
            table.setHorizontalHeaderLabels(labels)
            table.setRowCount(len(sorted_values) + 1)
            for row, value in enumerate(sorted_values):
                name_item = QtWidgets.QTableWidgetItem(value)
                name_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                name_item.setBackground(QBrush(header_bg))
                table.setItem(row, 0, name_item)
                if by_band and split_mode:
                    for column, (mhz, band_name) in enumerate(bands, start=1):
                        counts = {
                            group: band_mode_counts.get(
                                (value, band_name, group), 0
                            )
                            for group in groups
                        }
                        spot_counts = {
                            group: 0
                            if counts[group]
                            else spot_band_mode_counts.get(
                                (value, band_name, group), 0
                            )
                            for group in groups
                        }
                        spot_targets = {
                            group: (value, mhz, MODE_GROUPS[group])
                            for group in groups
                            if spot_counts[group]
                        }
                        table.setCellWidget(
                            row,
                            column,
                            self._mode_cell(
                                groups,
                                counts,
                                cell_bg,
                                spot_counts=spot_counts,
                                spot_color=spot_color,
                                spot_targets=spot_targets,
                            ),
                        )
                elif by_band:
                    for column, (mhz, band_name) in enumerate(bands, start=1):
                        count = band_counts.get((value, band_name), 0)
                        spot_count = (
                            0
                            if count
                            else spot_band_counts.get((value, band_name), 0)
                        )
                        if count:
                            item = QtWidgets.QTableWidgetItem(str(count))
                            self._color_item(item, True, cell_bg)
                        elif spot_count:
                            item = QtWidgets.QTableWidgetItem(str(spot_count))
                            self._color_item(item, False, spot_color)
                            self._spot_cells[(row, column)] = (
                                value,
                                mhz,
                                mode_filter,
                            )
                        else:
                            item = QtWidgets.QTableWidgetItem("")
                            self._color_item(item, False, cell_bg)
                        table.setItem(row, column, item)
                else:
                    for column, group in enumerate(groups, start=1):
                        count = mode_counts.get((value, group), 0)
                        spot_count = (
                            0 if count else spot_mode_counts.get((value, group), 0)
                        )
                        if count:
                            item = QtWidgets.QTableWidgetItem(str(count))
                            self._color_item(item, True, cell_bg)
                        elif spot_count:
                            item = QtWidgets.QTableWidgetItem(str(spot_count))
                            self._color_item(item, False, spot_color)
                            self._spot_cells[(row, column)] = (
                                value,
                                None,
                                MODE_GROUPS.get(group, ()),
                            )
                        else:
                            item = QtWidgets.QTableWidgetItem("")
                            self._color_item(item, False, cell_bg)
                        table.setItem(row, column, item)
                total_value = row_mult_totals.get(value, 0)
                total = QtWidgets.QTableWidgetItem(
                    str(total_value) if total_value else ""
                )
                total.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                total.setBackground(QBrush(total_bg))
                table.setItem(row, len(labels) - 1, total)

            # Bottom summary: distinct worked values, per-column totals,
            # and the overall worked-mult total; spots are excluded.
            summary_row = len(sorted_values)
            distinct = len(worked_values)
            distinct_item = QtWidgets.QTableWidgetItem(str(distinct) if distinct else "")
            self._color_item(distinct_item, False, total_bg)
            table.setItem(summary_row, 0, distinct_item)
            if by_band and split_mode:
                for column, (_mhz, band_name) in enumerate(bands, start=1):
                    counts = {
                        group: band_mode_totals.get((band_name, group), 0)
                        for group in groups
                    }
                    table.setCellWidget(
                        summary_row,
                        column,
                        self._mode_cell(
                            groups,
                            counts,
                            total_bg,
                            highlight_worked=False,
                            zero_as_group=False,
                        ),
                    )
            elif by_band:
                for column, (_mhz, band_name) in enumerate(bands, start=1):
                    total = band_mult_totals.get(band_name, 0)
                    item = QtWidgets.QTableWidgetItem(str(total) if total else "")
                    self._color_item(item, False, total_bg)
                    table.setItem(summary_row, column, item)
            else:
                for column, group in enumerate(groups, start=1):
                    total = mode_mult_totals.get(group, 0)
                    item = QtWidgets.QTableWidgetItem(str(total) if total else "")
                    self._color_item(item, False, total_bg)
                    table.setItem(summary_row, column, item)
            overall_item = QtWidgets.QTableWidgetItem(str(overall_total))
            self._color_item(overall_item, False, total_bg)
            table.setItem(summary_row, len(labels) - 1, overall_item)
        table.resizeColumnsToContents()
        table.resizeRowsToContents()
        table.verticalScrollBar().setValue(vertical_scroll)
        table.horizontalScrollBar().setValue(horizontal_scroll)
        if table.columnCount() != old_column_count:
            # A column-count change resets the scrollbars before the new
            # layout ranges are calculated, so restore after the event loop.
            QTimer.singleShot(
                0,
                lambda: self._restore_scroll(vertical_scroll, horizontal_scroll),
            )

    def _restore_scroll(self, vertical: int, horizontal: int) -> None:
        self.table.verticalScrollBar().setValue(vertical)
        self.table.horizontalScrollBar().setValue(horizontal)

    def set_slot(self) -> None:
        if self.slot_keys is not None:
            return
        action = self.sender()
        self.slot = int(action.slot)
        self.pref["multiplier_slot"] = self.slot
        Preferences.save()
        self._update_title()
        self.get_log()

    def set_show_all_mults(self) -> None:
        action = self.sender()
        self.pref["tracker_all_mults"] = action.isChecked()
        Preferences.save()
        self.get_log()

    def _has_universe(self) -> bool:
        contest = self._contest()
        slot_info = self._slot_info()
        if contest is None or slot_info is None:
            return False
        return self._slot_universe(contest, slot_info) is not None

    def set_show_spots(self) -> None:
        action = self.sender()
        self.pref["tracker_show_spots"] = action.isChecked()
        Preferences.save()
        self.get_log()

    def set_tracker_scroll_to(self) -> None:
        action = self.sender()
        self.pref["tracker_scroll_to"] = action.isChecked()
        Preferences.save()

    def _build_context_menu(self) -> QMenu:
        menu = QMenu(self)
        contest = self._contest()
        slots = contest.multiplier_slots() if contest is not None else ()
        if self.slot_keys is None and slots:
            slot_group = QtGui.QActionGroup(menu)
            slot_group.setExclusive(True)
            for slot, name, _key, _per in slots:
                action = menu.addAction(name, self.set_slot)
                action.slot = slot
                action.setCheckable(True)
                action.setChecked(slot == self.slot)
                slot_group.addAction(action)
            menu.addSeparator()

        show_all = menu.addAction("Show all mults", self.set_show_all_mults)
        show_all.setCheckable(True)
        show_all.setChecked(bool(self.pref.get("tracker_all_mults", True)))
        show_all.setEnabled(self._has_universe())

        show_spots = menu.addAction("Show spots", self.set_show_spots)
        show_spots.setCheckable(True)
        show_spots.setChecked(bool(self.pref.get("tracker_show_spots", True)))
        show_spots.setEnabled(self._supports_spots())

        scroll_to = menu.addAction("Scroll to current", self.set_tracker_scroll_to)
        scroll_to.setCheckable(True)
        scroll_to.setChecked(bool(self.pref.get("tracker_scroll_to", True)))
        return menu

    def _context_menu(self, pos) -> None:
        menu = self._build_context_menu()
        menu.exec(self.table.mapToGlobal(pos))
        menu.deleteLater()

    def scroll_to_mult(self, msg: dict) -> None:
        """Scroll to the multiplier value for the active slot in *msg*."""
        if not self.pref.get("tracker_scroll_to", True):
            return
        slot_info = self._slot_info()
        if slot_info is None:
            return
        slot, _name, key, _per = slot_info
        if slot is None:
            field = FALLBACK_MESSAGE_KEYS.get(key, "")
            value = str(msg.get(field, "") or "") if field else ""
        else:
            mults = msg.get("mults", {}) or {}
            value = str(mults.get(str(slot), "") or "")
        if not value:
            return
        table = self.table
        last_row = table.rowCount() - (1 if self._has_summary_row else 0)
        if not table.horizontalHeader().isVisible():
            for row in range(last_row):
                for column in range(table.columnCount()):
                    item = table.item(row, column)
                    if item is not None and item.text().upper() == value.upper():
                        table.scrollToItem(item)
                        return
            return
        for row in range(last_row):
            item = table.item(row, 0)
            if item is not None and item.text().upper() == value.upper():
                table.scrollToItem(item)
                return

    def msg_from_main(self, msg: dict) -> None:
        """Process messages from the main window."""
        cmd = msg.get("cmd", "")
        if cmd == "DARKMODE":
            if self.active and self.isVisible():
                self.get_log()
            return
        if not (self.active and self.isVisible()):
            return
        if cmd in (
            "UPDATELOG",
            "CONTACTCHANGED",
            "DELETE",
            "DELETED",
            "NEWDB",
        ):
            self.get_log()
        elif cmd == "SCROLLTOMULT":
            self.scroll_to_mult(msg)

    def closeEvent(self, event) -> None:
        if self.parent().main_window_closing is False:
            self.action.setChecked(False)
        self.multiplierwindow_closed.emit()
        event.accept()
