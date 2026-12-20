"""
not1mm Contest logger
Email: michael.bridak@gmail.com
GPL V3
Class: SpotListWindow
Purpose: Standalone dock widget listing spots from the spots table.
"""

import html
import logging

from PyQt6 import QtGui
from PyQt6.QtCore import Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtWidgets import QDockWidget, QMenu

from not1mm import fsutils
from not1mm.lib import theme
from not1mm.lib.i18n import load_ui
from not1mm.lib.preferences import Preferences
from not1mm.lib.spots import (
    SPOTS_LEVEL,
    SPOT_SORT_ORDER,
    SpotLineData,
    parse_spot_href,
    spot_href,
)

logger = logging.getLogger(__name__)

UPDATE_INTERVAL = 1000


class SpotListWindow(QDockWidget):
    """The Spot List window."""

    message = pyqtSignal(dict)
    spotlistwindow_closed = pyqtSignal()

    def __init__(self, action, spots, dark: bool = False):
        super().__init__()
        self.action = action
        self.spots = spots
        self.settings = Preferences.data()
        self.spot_colors = theme.get_spot_colors(dark)
        self.active = False
        self.dirty = True

        load_ui(self, fsutils.APP_DATA_PATH / "spotlist.ui")
        self.setObjectName("spotlist-window")
        self.spotListOutput.setOpenLinks(False)
        self.spotListOutput.anchorClicked.connect(self._spot_clicked)
        self.spotListOutput.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.spotListOutput.customContextMenuRequested.connect(self._context_menu)

        font = self.spotListOutput.font()
        font.setPointSize(self.settings.get("cluster_font_size", 10))
        self.spotListOutput.setFont(font)

        self.spots.changed.connect(self.mark_dirty)
        self.update_timer = QTimer(self)
        self.update_timer.timeout.connect(self.update_timer_tick)
        self.update_timer.start(UPDATE_INTERVAL)
        self.update_spots()

    def setActive(self, mode: bool) -> None:
        self.active = bool(mode)

    def mark_dirty(self) -> None:
        self.dirty = True

    def _level(self) -> int:
        try:
            level = int(self.settings.get("spotlist_spots_level", 0))
        except (TypeError, ValueError):
            return 0
        return level if level in SPOTS_LEVEL else 0

    def update_timer_tick(self) -> None:
        if not self.dirty:
            return
        if self.active is False or not self.isVisible():
            return
        self.update_spots()

    def _line(self, row: dict) -> str:
        ts = str(row.get("ts") or "")
        clock = ts[11:16] if len(ts) >= 16 else ""
        spotter = str(row.get("spotter") or "")
        spotter = f"{spotter}:" if spotter else ""
        mode = str(row.get("mode") or "")
        call = str(row.get("callsign") or "")
        points = int(row.get("Points") or 0)
        bearing = row.get("bearing")
        bearing_text = f"{int(bearing)}°" if bearing is not None else ""
        comment = str(row.get("comment") or "")
        return "  ".join(
            [
                clock,
                f"{spotter:<10}",
                f"{float(row.get('freq') or 0):8.1f}",
                f"{mode:<4}",
                f"{call:<12}",
                f"{points:>3}p",
                f"{bearing_text:>4}",
                comment,
            ]
        ).rstrip()

    def update_spots(self) -> None:
        self.dirty = False
        rows = self.spots.getspots_for_list(
            self._level(), self.settings.get("spotlist_sort", "frequency")
        )
        vertical_scroll = self.spotListOutput.verticalScrollBar().value()
        horizontal_scroll = self.spotListOutput.horizontalScrollBar().value()
        parts = []
        for row in rows:
            message, color, _ = theme.spot_status(row, self.spot_colors)
            text = html.escape(self._line(row))
            span = (
                f"<span style='color: {color.name()}; white-space: pre-wrap;' "
                f"title='{html.escape(message)}'>{text}</span>"
            )
            href = html.escape(spot_href(row))
            parts.append(
                f"<div><a href='{href}' style='text-decoration: none;'>"
                f"{span}</a></div>"
            )
        self.spotListOutput.setHtml("".join(parts))
        block = self.spotListOutput.document().begin()
        for row in rows:
            if not block.isValid():
                break
            block.setUserData(SpotLineData(row))
            block = block.next()
        self.spotListOutput.verticalScrollBar().setValue(vertical_scroll)
        self.spotListOutput.horizontalScrollBar().setValue(horizontal_scroll)

    def _spot_clicked(self, url: QUrl) -> None:
        """Tune to the spot behind a clicked line."""
        cmd = parse_spot_href(url.toString())
        if cmd is not None:
            self.message.emit(cmd)

    def set_spots_level(self) -> None:
        action = self.sender()
        self.settings["spotlist_spots_level"] = action.level
        Preferences.save()
        self.mark_dirty()

    def set_sort_order(self) -> None:
        action = self.sender()
        self.settings["spotlist_sort"] = action.sort_order
        Preferences.save()
        self.mark_dirty()

    def _toggle_mark(self, row: dict) -> None:
        self.spots.set_marked(
            row["rowid"],
            row["callsign"],
            row["freq"],
            not bool(row.get("IsMarked")),
        )
        self.mark_dirty()

    def _delete_spot(self, row: dict) -> None:
        self.spots.delete_spot(row["rowid"], row["callsign"], row["freq"])
        self.mark_dirty()

    def _row_at(self, pos) -> dict | None:
        cursor = self.spotListOutput.cursorForPosition(pos)
        data = cursor.block().userData()
        if not isinstance(data, SpotLineData):
            return None
        return self.spots.get_spot_by_rowid(data.spot.get("rowid"))

    def _build_context_menu(self, row: dict | None = None) -> QMenu:
        menu = QMenu(self)
        if row is not None:
            callsign = row.get("callsign")
            if row.get("IsMarked"):
                menu.addAction(f"Unmark {callsign}", lambda: self._toggle_mark(row))
            else:
                menu.addAction(f"Mark {callsign}", lambda: self._toggle_mark(row))
            menu.addAction(f"Delete {callsign}", lambda: self._delete_spot(row))
            menu.addSeparator()

        level_group = QtGui.QActionGroup(menu)
        level_group.setExclusive(True)
        current_level = self._level()
        for level, label in SPOTS_LEVEL.items():
            action = menu.addAction(label, self.set_spots_level)
            action.level = level
            action.setCheckable(True)
            action.setChecked(level == current_level)
            level_group.addAction(action)

        menu.addSeparator()

        sort_group = QtGui.QActionGroup(menu)
        sort_group.setExclusive(True)
        current_sort = self.settings.get("spotlist_sort", "frequency")
        for sort_order in SPOT_SORT_ORDER:
            action = menu.addAction(f"Sort by {sort_order}", self.set_sort_order)
            action.sort_order = sort_order
            action.setCheckable(True)
            action.setChecked(sort_order == current_sort)
            sort_group.addAction(action)
        return menu

    def _context_menu(self, pos) -> None:
        menu = self._build_context_menu(self._row_at(pos))
        menu.exec(self.spotListOutput.mapToGlobal(pos))
        menu.deleteLater()

    def msg_from_main(self, packet) -> None:
        """Process messages from the main screen."""
        if packet.get("cmd", "") == "DARKMODE":
            self.spot_colors = theme.get_spot_colors(bool(packet.get("state", False)))
            self.mark_dirty()

    def closeEvent(self, _event: QtGui.QCloseEvent) -> None:
        """Triggered when instance closes."""
        if self.parent().main_window_closing is False:
            self.action.setChecked(False)
        self.spotlistwindow_closed.emit()
        _event.accept()
