"""
not1mm Contest logger
Email: michael.bridak@gmail.com
GPL V3
Class: CheckWindow
Purpose: Onscreen widget to show possible matches to callsigns entered in the main window.
"""

import logging
import queue
from dataclasses import dataclass

from PyQt6.QtCore import QTimer, pyqtSignal
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QApplication, QDockWidget, QLabel, QVBoxLayout, QWidget
from rapidfuzz.distance import Levenshtein

from not1mm import fsutils
from not1mm.lib.database import DataBase
from not1mm.lib.i18n import load_ui
from not1mm.lib.preferences import Preferences
from not1mm.lib.super_check_partial import SCP

logger = logging.getLogger(__name__)


class CheckWindow(QDockWidget):
    """The check window. Shows list or probable stations."""

    @dataclass
    class BackgroundColors:
        """Background color data for the checkpartial call signs."""

        character_remove_color: str
        character_add_color: str
        character_match_color: str

    message = pyqtSignal(dict)
    dbname = None
    pref = {}  # noqa: RUF012
    call = None
    masterLayout: QVBoxLayout = None
    dxcLayout: QVBoxLayout = None
    qsoLayout: QVBoxLayout = None
    background_colors_cache: BackgroundColors | None = None
    checkwindow_closed = pyqtSignal()

    masterScrollWidget: QWidget = None

    def __init__(self, action):
        super().__init__()
        self.action = action
        self.active = False
        self.load_pref()
        self.dbname = fsutils.USER_DATA_PATH / self.pref.get(
            "current_database", "ham.db"
        )
        self.database = DataBase(self.dbname, fsutils.APP_DATA_PATH)
        self.database.current_contest = self.pref.get("contest", 0)

        load_ui(self, fsutils.APP_DATA_PATH / "checkwindow.ui")
        self.mscp = SCP(fsutils.APP_DATA_PATH)
        self._udpwatch = None
        self.udp_fifo = queue.Queue()

        # Debounce the per-keystroke list rebuilds so a burst of callsign
        # edits coalesces into a single refresh instead of one per keystroke.
        self._pending_spots = None
        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(150)
        self._refresh_timer.timeout.connect(self._refresh)

        # Per-layout pools of label widgets reused across refreshes, so we
        # never recreate a QLabel (and its QTextDocument) just to show new text.
        self._label_pools = {}

        def invalidate_background_colors_cache_on_mode_change():
            self.background_colors_cache = None

        QApplication.instance().styleHints().colorSchemeChanged.connect(
            invalidate_background_colors_cache_on_mode_change
        )

    def msg_from_main(self, packet):
        """Process messages from the main window."""

        if packet.get("cmd", "") == "UPDATELOG":
            self._refresh_timer.stop()
            self._pending_spots = None
            self.clear_lists()
            return

        if self.active is False:
            return
        if packet.get("cmd", "") == "CALLCHANGED":
            self.call = packet.get("call", "")
            self._refresh_timer.start()
            return
        if packet.get("cmd", "") == "CHECKSPOTS":
            self.call = packet.get("call", self.call)
            self._pending_spots = packet.get("spots", [])
            self._refresh_timer.start()
            return
        if packet.get("cmd", "") == "NEWDB":
            ...

    def _refresh(self):
        """Rebuild the master, log and telnet match lists from the latest
        callsign and spots. Called once per debounce window."""
        call = self.call or ""
        self.master_list(call)
        self.log_list(call)
        spots = self._pending_spots
        if spots is not None:
            self.telnet_list(spots)
            self._pending_spots = None

    def setActive(self, mode: bool):
        self.active = bool(mode)

    def item_clicked(self, item):
        """docstring for item_clicked"""
        if item:
            cmd = {}
            cmd["cmd"] = "CHANGECALL"
            cmd["call"] = item
            self.message.emit(cmd)

    def load_pref(self) -> None:
        """
        Load preference file to get current db filename and sets the initial darkmode state.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """
        self.pref = Preferences.data()

    def clear_lists(self) -> None:
        """
        Clear match lists.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """
        self.populate_layout(self.masterLayout, [])
        self.populate_layout(self.qsoLayout, [])
        self.populate_layout(self.dxcLayout, [])

    def master_list(self, call: str) -> None:
        """
        Get MASTER.SCP matches to call and display in list.

        Parameters
        ----------
        call : str
        Call to get matches for

        Returns
        -------
        None
        """
        self.populate_layout(self.masterLayout, self.mscp.super_check(call))

    def log_list(self, call: str) -> None:
        """
        Get log matches to call and display in list.

        Parameters
        ----------
        call : str
        Call to get matches for

        Returns
        -------
        None
        """
        result = self.database.get_like_calls_and_bands(call) if call else {}
        self.populate_layout(self.qsoLayout, result)

    def telnet_list(self, spots: list) -> None:
        """
        Get telnet matches to call and display in list.

        Parameters
        ----------
        spots : list
        List of spots to get matches for

        Returns
        -------
        None
        """
        calls = [x.get("callsign") for x in spots if x.get("callsign")]
        self.populate_layout(self.dxcLayout, calls)

    def populate_layout(self, layout, call_list) -> None:
        """Rebuild a layout from call_list, reusing existing label widgets."""
        background_colors = self.background_colors_for_mode()
        call_items = []
        for call in call_list:
            if call and self.call:
                label_text = ""
                diff_score = 0
                for tag, i1, i2, j1, j2 in Levenshtein.opcodes(call, self.call):
                    if tag == "equal":
                        label_text += call[i1:i2]
                        continue
                    elif tag == "replace":
                        label_text += f"<span style='background-color: {background_colors.character_remove_color};'>{call[i1:i2]}</span>"
                        diff_score += max((i2 - i1), (j2 - j1)) * (len(call) + 1 - i2)
                    elif tag == "insert" or tag == "delete":
                        label_text += f"<span style='background-color: {background_colors.character_add_color};'>{call[i1:i2]}</span>"
                        diff_score += max((i2 - i1), (j2 - j1)) * (len(call) - i2)
                if call == self.call:
                    label_text = f"<span style='background-color: {background_colors.character_match_color};'>{call}</span>"
                call_items.append((diff_score, label_text, call))

        call_items.sort(key=lambda x: x[0])

        pool = self._label_pools.setdefault(layout, [])

        # Detach the existing labels and trailing stretch from the layout,
        # keeping the labels alive in the pool so they can be reused.
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                pool.append(widget)

        for _, label_text, call in call_items:
            if pool:
                label = pool.pop()
            else:
                label = CallLabel(callback=self.item_clicked)
            label.setText(label_text)
            label.call = call
            label.show()
            layout.addWidget(label)

        layout.addStretch(0)

    def background_colors_for_mode(self) -> "CheckWindow.BackgroundColors":
        """Returns appropriate background colors depending on dark or light mode.

        These are used for the checkpartial call signs.
        """
        if self.background_colors_cache is None:
            palette = self.widget.palette()
            text_lightness = palette.windowText().color().lightness()
            background_lightness = palette.window().color().lightness()
            if background_lightness < text_lightness:
                # dark mode – Catppuccin Mocha
                self.background_colors_cache = CheckWindow.BackgroundColors(
                    character_remove_color="#d20f39",
                    character_add_color="#0c3589",
                    character_match_color="#1e5713",
                )
            else:
                # light mode – Catppuccin Latte
                self.background_colors_cache = CheckWindow.BackgroundColors(
                    character_remove_color="#f38ba8",
                    character_add_color="#89b4fa",
                    character_match_color="#a6e3a1",
                )
        return self.background_colors_cache

    def closeEvent(self, event) -> None:
        if self.parent().main_window_closing is False:
            self.action.setChecked(False)
        self.checkwindow_closed.emit()
        event.accept()


class CallLabel(QLabel):
    call: str = None

    def __init__(
        self,
        *args,
        call=None,
        callback=None,
    ):
        super().__init__(*args)
        self.call = call
        self.callback = callback

    def mouseReleaseEvent(self, e: QMouseEvent) -> None:
        if self.call and self.callback:
            self.callback(self.call)
