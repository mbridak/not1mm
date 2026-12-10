#!/usr/bin/env python3
"""
not1mm Contest logger
Email: michael.bridak@gmail.com
GPL V3
Class: BandMapWindow
Purpose: Onscreen widget to show realtime spots from an AR cluster.
"""

import logging
from decimal import Decimal

from PyQt6 import QtCore, QtGui, QtWidgets
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import QDockWidget, QStyle

from not1mm import fsutils
from not1mm.lib.ham_utility import band2banddef
from not1mm.lib.i18n import load_ui
from not1mm.lib.preferences import Preferences
from not1mm.lib.spots import is_new_mult_spot

# from not1mm.lib.multicast import Multicast

logger = logging.getLogger(__name__)

PIXELSPERSTEP = 10
UPDATE_INTERVAL = 2000
SAME_FREQ = 0.005  # 5 Hz; spots within this distance of the RX frequency are considered to be on it.
SPOT_NEAR_PHONE = 0.5  # 500 Hz; phone spots this close to the RX freq are near it.


class BandMapScene(QtWidgets.QGraphicsScene):
    """
    QGraphicsScene class with custom context menu hook.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.parent = parent

    def new_spots_clear_frequency_menu(self, action):
        self.parent.settings["bandmap_spots_clear_freq"] = action.isChecked()
        Preferences.save()

    def contextMenuEvent(self, event):
        menu = QtWidgets.QMenu()

        item = self.itemAt(event.scenePos(), QtGui.QTransform())
        # Only the spot labels carry a callsign.  The frequency marks are
        # QGraphicsPolygonItem, which is not a QObject and has no property()
        # at all, so the menu belongs to the labels alone.
        callsign = None
        if isinstance(item, QtWidgets.QGraphicsTextItem):
            callsign = item.property("callsign")
        if callsign:
            freq = item.property("freq")
            comment = item.toolTip()

            menu.addAction(
                "Confirm",
                lambda: self.parent.spots.addspot(
                    {
                        "callsign": callsign,
                        "freq": freq,
                        "comment": comment,
                    },
                    True,
                ),
            )
            if "MARKED" in comment:
                menu.addAction(
                    "Unmark",
                    lambda: self.parent.spots.addspot(
                        {
                            "callsign": callsign,
                            "freq": freq,
                            "comment": comment.replace("MARKED", ""),
                        },
                        True,
                    ),
                )
            else:
                menu.addAction(
                    "Mark",
                    lambda: self.parent.spots.markspot(
                        {
                            "callsign": callsign,
                            "freq": freq,
                            "comment": comment + " MARKED",
                        },
                        True,
                    ),
                )
            menu.addAction(
                "Delete", lambda: self.parent.spots.delete_spot(callsign, freq)
            )
            menu.addSeparator()

        action = menu.addAction(
            "New spots clear frequency",
            lambda: self.new_spots_clear_frequency_menu(action),
        )
        action.setCheckable(True)
        if self.parent.settings.get("bandmap_spots_clear_freq", False):
            action.setChecked(True)

        menu.exec(event.screenPos())
        # Confirm/Mark/Unmark/Delete mutate the store, which emits changed;
        # the window's refresh timer picks that up.


class BandMapWindow(QDockWidget):
    """The BandMapWindow class."""

    default_zoom = 5
    zoom_levels = [  # kHz per tick, decimal digits  # noqa: RUF012
        (0.04, 1),
        (0.1, 1),
        (0.2, 0),
        (0.4, 0),
        (1, 0),
        (2, 0),  # default level (index 5)
        (4, 0),
        (10, 0),
    ]
    currentBand = band2banddef("20m")
    txMark = []  # noqa: RUF012
    rxMark = []  # noqa: RUF012
    rx_freq = None
    something = None
    lineitemlist = []  # noqa: RUF012
    textItemList = []  # noqa: RUF012
    connected = False
    test_for_data = None
    bandwidth = 0
    bandwidth_mark = []  # noqa: RUF012
    spot_near = ("", False)
    worked_list = {}  # noqa: RUF012
    dupe_type = 2  # default: work each band
    multicast_interface = None
    text_color = QColor(45, 45, 45)
    worked_color = QColor(128, 128, 128)

    dark_text_color = QColor(205, 214, 244)  # Catppuccin Mocha Text
    dark_worked_color = QColor(108, 112, 134)  # Catppuccin Mocha Overlay0
    dark_marked_color = QColor(249, 226, 175)  # Catppuccin Mocha Yellow
    dark_mult_color = QColor(166, 227, 161)  # Catppuccin Mocha Green

    light_text_color = QColor(76, 79, 105)  # Catppuccin Latte Text
    light_worked_color = QColor(156, 160, 176)  # Catppuccin Latte Overlay0
    light_marked_color = QColor(223, 142, 29)  # Catppuccin Latte Yellow
    light_mult_color = QColor(64, 160, 43)  # Catppuccin Latte Green
    cluster_expire = pyqtSignal(str)
    message = pyqtSignal(dict)
    bandmapwindow_closed = pyqtSignal()

    def __init__(self, action, spots):
        super().__init__()
        self.action = action
        self.settings = Preferences.data()
        self.spots = spots
        self.active = False
        self.dirty = False
        self._udpwatch = None

        load_ui(self, fsutils.APP_DATA_PATH / "bandmap.ui")
        # self.thefont = QFont("JetBrains Mono", 10, QFont.Weight.Thin)
        self.thefont = QFont("JetBrains Mono", 10)
        self.clear_spot_olderSpinBox.setValue(
            int(self.settings.get("cluster_expire", 1))
        )
        self.spots.set_agetime(self.clear_spot_olderSpinBox.value())
        self.clear_spot_olderSpinBox.valueChanged.connect(self.spot_aging_changed)
        self.clearButton.clicked.connect(self.clear_spots)
        pixmapi = QStyle.StandardPixmap.SP_TrashIcon
        icon = self.style().standardIcon(pixmapi)
        self.clearButton.setIcon(icon)
        self.clearmarkedButton.clicked.connect(self.clear_marked)
        self.clearmarkedButton.setIcon(icon)
        self.zoominButton.clicked.connect(self.zoom_in)
        self.zoomoutButton.clicked.connect(self.zoom_out)
        self.spots.changed.connect(self.mark_dirty)
        self.bandmap_scene = BandMapScene(self)
        self.bandmap_scene.setFont(self.thefont)
        self.bandmap_scene.clear()
        self.bandmap_scene.setFocusOnTouch(False)
        self.bandmap_scene.selectionChanged.connect(self.spot_clicked)
        self.freq = 0.0
        self.keepRXCenter = False
        self.update_timer = QtCore.QTimer()
        self.update_timer.timeout.connect(self.update_station_timer)
        self.update_timer.start(UPDATE_INTERVAL)
        self.setDarkMode()
        self.update()
        self.request_workedlist()

    def setActive(self, mode: bool):
        self.active = bool(mode)
        self.request_workedlist()

    def is_dupe(self, call: str) -> bool:
        """Return True if the call is worked on the current band."""
        return self.currentBand.band_mhz in self.worked_list.get(call, [])

    def spots_after(self, spots: list, call: str) -> list:
        """
        Return the spots after call.

        The spots begin with the spots on the RX frequency, then follow the
        spots in the jump direction. If call is on the RX frequency, return
        the spots after it, else the spots after all spots on the RX
        frequency. Thus the jumps also go through several spots on one
        frequency.
        """
        on_freq = [
            spot.get("callsign")
            for spot in spots
            if abs(spot.get("freq") - self.rx_freq) < SAME_FREQ
        ]
        start = on_freq.index(call) + 1 if call in on_freq else len(on_freq)
        return spots[start:]

    def set_spot_near(self, call: str, dupe: bool) -> None:
        """Send the spot near the VFO to the main window, if it changed."""
        if (call, dupe) != self.spot_near:
            self.spot_near = (call, dupe)
            self.message.emit({"cmd": "SPOTNEAR", "call": call, "dupe": dupe})

    def send_spot_near(self, mode: str) -> None:
        """
        Send the spot nearest to the RX frequency to the main window.

        On one frequency, the spots that are not dupes come first.
        """
        # A spot is on the dial frequency. The SSB passband is on one side of
        # it, thus the radio bandwidth is too wide. Use a fixed value for phone.
        # For other modes, use the radio bandwidth. If there is none, use 0.25.
        if mode in ("LSB", "USB", "AM", "FM", "SSB"):
            tolerance = SPOT_NEAR_PHONE
        elif self.bandwidth:
            tolerance = self.bandwidth / 2 / 1000
        else:
            tolerance = 0.25
        spots = self.spots.getspotsinband(
            self.rx_freq - tolerance, self.rx_freq + tolerance
        )
        spot = min(
            spots,
            key=lambda spot: (
                abs(spot.get("freq") - self.rx_freq),
                self.is_dupe(spot.get("callsign")),
                spot.get("callsign"),
            ),
            default={},
        )
        call = spot.get("callsign", "")
        self.set_spot_near(call, self.is_dupe(call))

    def tune_to_spot(self, spot: dict) -> None:
        """Tune to the spot."""
        cmd = {}
        cmd["cmd"] = "TUNE"
        cmd["freq"] = spot.get("freq", self.rx_freq)
        cmd["spot"] = spot.get("callsign", "")
        self.message.emit(cmd)

    def msg_from_main(self, packet):
        """Process messages from the main screen."""
        if self.active is False or not self.isVisible():
            return
        if packet.get("cmd", "") == "RADIO_STATE":
            self.set_band(packet.get("band", ""))
            try:
                if self.rx_freq != float(packet.get("vfoa")) / 1000:
                    self.rx_freq = float(packet.get("vfoa")) / 1000
                    self.center_on_rxfreq()
            except ValueError:
                print(f"vfo value error {packet.get('vfoa')}")
                logger.debug(f"vfo value error {packet.get('vfoa')}")
                return
            bw_returned = packet.get("bw", "0")
            if not bw_returned.isdigit():
                bw_returned = "0"
            self.bandwidth = int(bw_returned)
            step, _ = self.determine_step_digits()
            self.drawTXRXMarks(step)
            self.send_spot_near(packet.get("mode", ""))
            return
        if packet.get("cmd", "") in ("NEXTSPOT", "PREVSPOT") and self.rx_freq:
            if packet.get("cmd", "") == "NEXTSPOT":
                spots = self.spots.getspotsinband(
                    self.rx_freq - SAME_FREQ, self.currentBand.end
                )
            else:
                spots = self.spots.getspotsinband(
                    self.currentBand.start, self.rx_freq + SAME_FREQ
                )[::-1]
            # Skip the dupes.
            for spot in self.spots_after(spots, packet.get("call", "")):
                if not self.is_dupe(spot.get("callsign")):
                    self.tune_to_spot(spot)
                    break
            return

        if packet.get("cmd", "") == "FINDDX":
            dx = packet.get("dx", "")
            spot = self.spots.get_matching_spot(
                dx, self.currentBand.start, self.currentBand.end
            )
            if spot:
                cmd = {}
                cmd["cmd"] = "TUNE"
                cmd["freq"] = spot.get("freq", self.rx_freq)
                cmd["spot"] = spot.get("callsign", "")
                self.message.emit(cmd)
            return
        if packet.get("cmd", "") == "WORKED":
            self.worked_list = packet.get("worked", {})
            self.dupe_type = packet.get("dupe_type", 2)
            logger.debug("%s", f"{self.worked_list}")
            self.mark_dirty()
            return
        if packet.get("cmd", "") == "CALLCHANGED":
            call = packet.get("call", "")
            if call:
                result = self.spots.get_like_calls(call)
                if result:
                    cmd = {}
                    cmd["cmd"] = "CHECKSPOTS"
                    cmd["spots"] = result
                    self.message.emit(cmd)
                    return
            cmd = {}
            cmd["cmd"] = "CHECKSPOTS"
            cmd["spots"] = []
            self.message.emit(cmd)
            return
        if packet.get("cmd", "") == "DARKMODE":
            self.setDarkMode()

    def is_it_dark(self) -> bool:
        """Returns if the DE has a dark theme active."""
        hints = QtGui.QGuiApplication.styleHints()
        scheme = hints.colorScheme()
        return scheme == Qt.ColorScheme.Dark

    def setDarkMode(self):
        """Set dark mode"""

        setdarkmode = self.is_it_dark()
        if setdarkmode is True:
            self.text_color = self.dark_text_color
            self.worked_color = self.dark_worked_color
            self.update()
        else:
            self.text_color = self.light_text_color
            self.worked_color = self.light_worked_color
            self.update()

    def spot_clicked(self):
        """Tune to the spot that was selected on the bandmap."""
        for item in self.bandmap_scene.selectedItems():
            # Only the spot labels carry a freq.  The frequency marks are
            # QGraphicsPolygonItem, which is not a QObject and has no
            # property() at all, and the axis labels carry no freq either.
            if not isinstance(item, QtWidgets.QGraphicsTextItem):
                continue
            cmd = {}
            cmd["cmd"] = "TUNE"
            cmd["freq"] = item.property("freq")
            cmd["spot"] = item.toPlainText().split()[0]
            self.message.emit(cmd)

    def request_workedlist(self):
        """Request worked call list from logger"""
        cmd = {}
        cmd["cmd"] = "GETWORKEDLIST"
        self.message.emit(cmd)

    def mark_dirty(self):
        """Note that the store changed; the refresh timer does the redraw."""
        self.dirty = True

    def update_station_timer(self):
        """Rebuild the scene at most once per interval, and only if needed."""
        if not self.dirty:
            return
        self.update_stations()

    def update(self):
        """doc"""
        try:
            self.update_timer.setInterval(UPDATE_INTERVAL)
        except AttributeError:
            ...
        # if self.active is False:
        #     return
        self.setWindowTitle(f"BandMap: {self.currentBand.name}")
        self.clear_all_callsign_from_scene()
        self.clear_freq_mark(self.rxMark)
        self.clear_freq_mark(self.txMark)
        self.clear_freq_mark(self.bandwidth_mark)
        self.bandmap_scene.clear()
        # self.bandmap_scene.setFont(self.font)
        self.bandmap_scene.setFont(self.thefont)
        step, _digits = self.determine_step_digits()
        span = self.currentBand.end - self.currentBand.start
        if span / step > 2000:
            step = max(step, round(span / 2000))
        steps = round(span / step) + 1
        self.graphicsView.setFixedSize(330, steps * PIXELSPERSTEP + 30)
        self.graphicsView.setScene(self.bandmap_scene)
        # self.graphicsView.setFont(self.font)
        self.graphicsView.setFont(self.thefont)
        for i in range(steps):  # Draw tickmarks
            length = 10
            if i % 5 == 0:
                length = 15
            self.bandmap_scene.addLine(
                10,
                i * PIXELSPERSTEP,
                length + 10,
                i * PIXELSPERSTEP,
                QtGui.QPen(self.text_color),
            )
            if i % 5 == 0:  # Add Frequency
                freq = self.currentBand.start + step * i
                # text = f"{freq:.3f}"
                text = "{1:.{0}f}".format(_digits, freq)
                self.something = self.bandmap_scene.addText(text)
                self.something.setFont(self.thefont)
                self.something.setDefaultTextColor(self.text_color)
                self.something.setPos(
                    -(self.something.boundingRect().width()) + 10,
                    i * PIXELSPERSTEP - (self.something.boundingRect().height() / 2),
                )

        freq = self.currentBand.end + step * steps
        endFreqDigits = f"{freq:.1f}"
        self.bandmap_scene.setSceneRect(
            160 - (len(endFreqDigits) * PIXELSPERSTEP), 0, 0, steps * PIXELSPERSTEP + 20
        )

        self.drawTXRXMarks(step)
        self.update_stations()

    def zoom_out(self):
        """The zoom out button was clicked"""
        zoom = self.settings.get("bandmap_zoom", self.default_zoom) + 1
        zoom = min(zoom, len(self.zoom_levels) - 1)  # clamp to valid values
        self.settings["bandmap_zoom"] = zoom
        self.update()
        self.center_on_rxfreq()

    def zoom_in(self):
        """The zoom in button was clicked"""
        zoom = self.settings.get("bandmap_zoom", self.default_zoom) - 1
        zoom = max(zoom, 0)  # clamp to valid values
        self.settings["bandmap_zoom"] = zoom
        self.update()
        self.center_on_rxfreq()

    def drawTXRXMarks(self, step):
        """doc"""
        if self.rx_freq:
            self.clear_freq_mark(self.bandwidth_mark)
            self.clear_freq_mark(self.rxMark)
            self.draw_bandwidth(
                self.rx_freq, step, QColor(30, 30, 180, 180), self.bandwidth_mark
            )
            self.drawfreqmark(self.rx_freq, step, QColor(30, 180, 30, 180), self.rxMark)

    def Freq2ScenePos(self, freq: float):
        """doc"""
        if not freq or freq < self.currentBand.start or freq > self.currentBand.end:
            return QtCore.QPointF()
        step, _digits = self.determine_step_digits()
        ret = QtCore.QPointF(
            0,
            (
                (Decimal(str(freq)) - Decimal(str(self.currentBand.start)))
                / Decimal(str(step))
            )
            * PIXELSPERSTEP,
        )
        return ret

    def center_on_rxfreq(self):
        """doc"""
        freq_pos = self.Freq2ScenePos(self.rx_freq).y()
        self.scrollArea.verticalScrollBar().setValue(
            int(freq_pos - (self.height() / 2) + 80)
        )

    def drawfreqmark(self, freq, _step, color, currentPolygon) -> None:
        """doc"""

        self.clear_freq_mark(currentPolygon)
        # do not show the freq mark if it is outside the bandmap
        if freq < self.currentBand.start or freq > self.currentBand.end:
            return

        Yposition = self.Freq2ScenePos(freq).y()

        poly = QtGui.QPolygonF()

        poly.append(QtCore.QPointF(21, Yposition))
        poly.append(QtCore.QPointF(10, Yposition - 7))
        poly.append(QtCore.QPointF(10, Yposition + 7))
        pen = QtGui.QPen()
        brush = QtGui.QBrush(color)
        currentPolygon.append(self.bandmap_scene.addPolygon(poly, pen, brush))

    def draw_bandwidth(self, freq, _step, color, currentPolygon) -> None:
        """bandwidth"""
        logger.debug("%s", f"mark:{currentPolygon} f:{freq} b:{self.bandwidth}")
        self.clear_freq_mark(currentPolygon)
        if freq < self.currentBand.start or freq > self.currentBand.end:
            return
        if freq and self.bandwidth:
            # color = QColor(30, 30, 180)
            bw_start = Decimal(str(freq)) - ((Decimal(str(self.bandwidth)) / 2) / 1000)
            bw_end = Decimal(str(freq)) + ((Decimal(str(self.bandwidth)) / 2) / 1000)
            logger.debug("%s", f"s:{bw_start} e:{bw_end}")
            Yposition_neg = self.Freq2ScenePos(bw_start).y()
            Yposition_pos = self.Freq2ScenePos(bw_end).y()
            poly = QtGui.QPolygonF()
            poly.append(QtCore.QPointF(15, Yposition_neg))
            poly.append(QtCore.QPointF(20, Yposition_neg))
            poly.append(QtCore.QPointF(20, Yposition_pos))
            poly.append(QtCore.QPointF(15, Yposition_pos))
            pen = QtGui.QPen()
            brush = QtGui.QBrush(color)
            currentPolygon.append(self.bandmap_scene.addPolygon(poly, pen, brush))

    def update_stations(self):
        """doc"""
        self.update_timer.setInterval(UPDATE_INTERVAL)
        if self.active is False or not self.isVisible():
            return
        self.dirty = False
        self.clear_all_callsign_from_scene()
        step, _digits = self.determine_step_digits()

        result = self.spots.getspotsinband(self.currentBand.start, self.currentBand.end)
        logger.debug(
            f"{len(result)} spots in range {self.currentBand.start} - {self.currentBand.end}"
        )

        entity = ""
        if result:
            # ⌾ ⦿ 🗼 ⛯ ⊕ ⊞ ⁙ ⁘ ⁕ ⌖ Ⓟ ✦ 🄿 🄿 Ⓢ 🅂 🏔
            min_y = 0.0
            for items in result:
                flag = " @"
                if "CW" in items.get("comment"):
                    flag = " ○"
                if "NCDXF B" in items.get("comment"):
                    flag = " 🗼"
                if "BCN " in items.get("comment"):
                    flag = " 🗼"
                if "FT8" in items.get("comment"):
                    flag = " ⦿"
                if "FT4" in items.get("comment"):
                    flag = " ⦿"
                if "RTTY" in items.get("comment"):
                    flag = " ⌾"
                if "POTA" in items.get("comment"):
                    flag += "[P]"
                if "SOTA" in items.get("comment"):
                    flag += "[S]"

                pen_color = self.text_color
                if "MARKED" in items.get("comment"):
                    setdarkmode = self.is_it_dark()
                    if setdarkmode is True:
                        pen_color = self.dark_marked_color
                    else:
                        pen_color = self.light_marked_color
                elif is_new_mult_spot(items):
                    if self.is_it_dark():
                        pen_color = self.dark_mult_color
                    else:
                        pen_color = self.light_mult_color
                if items.get("callsign") in self.worked_list:
                    call_bandlist = self.worked_list.get(items.get("callsign"))
                    if (
                        self.dupe_type == 1
                        or self.currentBand.band_mhz in call_bandlist
                    ):
                        pen_color = self.worked_color
                freq_y = (
                    (items.get("freq") - self.currentBand.start) / step
                ) * PIXELSPERSTEP
                text_y = max(min_y + 5, freq_y)
                self.lineitemlist.append(
                    self.bandmap_scene.addLine(
                        22, freq_y, 55, text_y, QtGui.QPen(pen_color)
                    )
                )
                text = self.bandmap_scene.addText(
                    items.get("callsign")
                    + flag
                    + entity
                    + " "
                    + items.get("ts").split()[1][:-3]
                )
                text.setFont(self.thefont)
                text.document().setDocumentMargin(0)
                text.setPos(60, text_y - (text.boundingRect().height() / 2))
                text.setFlags(
                    QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIsFocusable
                    | QtWidgets.QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
                    | text.flags()
                )
                text.setProperty("callsign", items.get("callsign"))
                text.setProperty("freq", items.get("freq"))
                text.setToolTip(items.get("comment"))
                text.setDefaultTextColor(pen_color)
                min_y = text_y + text.boundingRect().height() / 2
                self.textItemList.append(text)

    def determine_step_digits(self):
        """doc"""
        zoom = self.settings.get("bandmap_zoom", self.default_zoom)
        zoom = max(0, min(zoom, len(self.zoom_levels) - 1))
        step, digits = self.zoom_levels[zoom]

        if self.currentBand.start >= 50_000.0 and self.currentBand.start < 420_000.0:
            step = step * 10
            digits = 0
        elif (
            self.currentBand.start >= 420_000.0 and self.currentBand.start < 2300_000.0
        ):
            step = step * 100
            digits = 0

        return (step, digits)

    def set_band(self, band: str) -> None:
        """Change band being shown."""
        if band and band != self.currentBand.name:
            self.currentBand = band2banddef(band, unknown_band=True)
            self.update()

    def clear_all_callsign_from_scene(self) -> None:
        """Remove callsigns from the scene."""
        for items in self.textItemList:
            self.bandmap_scene.removeItem(items)
        self.textItemList.clear()
        for items in self.lineitemlist:
            self.bandmap_scene.removeItem(items)
        self.lineitemlist.clear()

    def clear_freq_mark(self, currentPolygon) -> None:
        """Remove frequency marks from the scene."""
        if currentPolygon:
            for mark in currentPolygon:
                self.bandmap_scene.removeItem(mark)
        currentPolygon.clear()

    def clear_spots(self) -> None:
        """Delete all spots from the database."""
        self.spots.delete_spots(0)

    def clear_marked(self) -> None:
        """Delete all marked spots."""
        self.spots.delete_marks()

    def spot_aging_changed(self) -> None:
        """Called when spot aging spinbox is changed."""
        self.spots.set_agetime(self.clear_spot_olderSpinBox.value())
        self.cluster_expire.emit(str(self.clear_spot_olderSpinBox.value()))

    def showContextMenu(self) -> None:
        """doc string for the linter"""

    def hideEvent(self, event: QtGui.QHideEvent) -> None:
        """Clear the spot near the VFO. A hidden bandmap gets no radio state."""
        self.set_spot_near("", False)
        super().hideEvent(event)

    def closeEvent(self, _event: QtGui.QCloseEvent) -> None:
        """Triggered when instance closes."""
        if self.parent().main_window_closing is False:
            self.action.setChecked(False)
        self.bandmapwindow_closed.emit()
        _event.accept()
