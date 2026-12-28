"""
not1mm Contest logger
Email: michael.bridak@gmail.com
GPL V3
Class: ClusterWindow
Purpose: Standalone dock widget for DX cluster traffic.
"""

import html
import logging
import re
from datetime import UTC, datetime
from typing import Any

from PyQt6 import QtGui, QtNetwork
from PyQt6.QtCore import Qt, QUrl, pyqtSignal
from PyQt6.QtWidgets import QDockWidget, QMenu

from not1mm import fsutils
from not1mm.lib import theme
from not1mm.lib.i18n import load_ui
from not1mm.lib.preferences import (
    Preferences,
    SECTION_CLUSTERS,
    cluster_display_name,
    cluster_entry,
    default_cluster_entry,
    get_entries,
    resolve_cluster_key,
)
from not1mm.lib.spots import (
    SPOTS_LEVEL,
    SpotLineData,
    parse_spot_href,
    spot_href,
)

logger = logging.getLogger(__name__)


def parse_cluster_spot(data: str) -> dict | None:
    """Split a ``DX de ...`` cluster line into a spot dict, or None."""
    parts = data.split()
    if len(parts) < 5:
        return None
    try:
        freq = float(parts[3])
    except ValueError:
        logger.debug("couldn't parse freq from datablock %s", data)
        return None
    return {
        "ts": datetime.now(UTC).isoformat(" ")[:19],
        "callsign": parts[4],
        "spotter": parts[2].rstrip(":"),
        "comment": " ".join(parts[5:-1]),
        "freq": freq,
    }


class ClusterWindow(QDockWidget):
    """The Cluster window."""

    message = pyqtSignal(dict)
    clusterwindow_closed = pyqtSignal()

    def __init__(
        self,
        action,
        spots,
        dark: bool = False,
        pref=None,
        selected_key=None,
    ):
        super().__init__()
        self.action = action
        self.spots = spots
        self.spot_colors = theme.get_spot_colors(dark)
        self.login_done = False

        self.clustertype = "unknown"
        self.pref = Preferences.data() if pref is None else pref
        self.connected = False
        self._connection_snapshot = None
        self.selected_key = resolve_cluster_key(self.pref, selected_key)
        load_ui(self, fsutils.APP_DATA_PATH / "clusterwindow.ui")
        self.setObjectName("cluster-window")
        self.clusterOutput.document().setMaximumBlockCount(1000)
        self.clusterOutput.setOpenLinks(False)
        self.clusterOutput.anchorClicked.connect(self._spot_clicked)
        self.clusterOutput.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.clusterOutput.customContextMenuRequested.connect(self._spot_level_menu)
        self.clusterInput.returnPressed.connect(self.input_to_cluster)
        self.connectButton.clicked.connect(self.cluster_connect)
        self.fontSizeMinus.clicked.connect(lambda: self._change_font_size(-1))
        self.fontSizePlus.clicked.connect(lambda: self._change_font_size(+1))
        self.selected_cluster.currentIndexChanged.connect(
            self._selected_cluster_changed
        )
        self._rebuild_cluster_combo()
        self._update_title()

        font = self.clusterOutput.font()
        font.setPointSize(self.pref.get("cluster_font_size", 10))
        self.clusterOutput.setFont(font)

        # wire up the socket
        self.socket = QtNetwork.QTcpSocket()
        self.test_for_data = self.socket.bytesAvailable
        self.socket.readyRead.connect(self.cluster_receive)
        self.socket.connected.connect(self.cluster_maybeconnected)
        self.socket.disconnected.connect(self.cluster_disconnected)
        self.socket.errorOccurred.connect(self.cluster_socket_error)

    def _cluster_entries(self) -> dict:
        entries = get_entries(self.pref, SECTION_CLUSTERS)
        if entries:
            return entries
        return {"cluster-1": default_cluster_entry()}

    def _rebuild_cluster_combo(self) -> None:
        entries = dict(self._cluster_entries())
        if self.connected and self._connection_snapshot is not None:
            name = self._connection_snapshot.get("name") or self.selected_key
            entries[self.selected_key] = {
                **entries.get(self.selected_key, {}),
                **self._connection_snapshot,
                "name": name,
            }
        elif self.selected_key not in entries:
            self.selected_key = resolve_cluster_key(self.pref, self.selected_key)
        self.selected_cluster.blockSignals(True)
        self.selected_cluster.clear()
        for key, entry in entries.items():
            name = str(entry.get("name", "") or key)
            self.selected_cluster.addItem(name, key)
        index = self.selected_cluster.findData(self.selected_key)
        if index != -1:
            self.selected_cluster.setCurrentIndex(index)
        self.selected_cluster.blockSignals(False)
        self.selected_cluster.setEnabled(not self.connected)

    def _selected_cluster_changed(self, index: int) -> None:
        if self.connected:
            return
        key = self.selected_cluster.itemData(index)
        if key in self._cluster_entries():
            self.selected_key = key
            self._update_title()

    def _update_title(self) -> None:
        if self.connected and self._connection_snapshot is not None:
            name = str(self._connection_snapshot.get("name", "") or self.selected_key)
        else:
            name = cluster_display_name(self.pref, self.selected_key)
        self.setWindowTitle(f"Cluster: {name}")

    def refresh_config(self) -> None:
        """Reload configured clusters, preserving the selected/connected key."""
        if not self.connected:
            self.selected_key = resolve_cluster_key(self.pref, self.selected_key)
        self._rebuild_cluster_combo()
        self._update_title()

    def append_message(
        self,
        message: str,
        color: QtGui.QColor | None = None,
        title: str = "",
        spot: dict | None = None,
    ) -> None:
        sb = self.clusterOutput.verticalScrollBar()
        # tolerance of 4 px to account for overscroll/elastic scrolling
        at_bottom = sb.value() >= sb.maximum() - 4

        if color is not None:
            message = (
                f"<span style='color: {color.name()}; white-space: pre-wrap;' "
                f"title='{html.escape(title)}'>"
                f"{html.escape(message)}</span>"
            )
            if spot is not None:
                message = (
                    f"<a href='{html.escape(spot_href(spot))}' "
                    f"style='text-decoration: none;'>{message}</a>"
                )
        self.clusterOutput.append(message)
        if spot is not None:
            cursor = QtGui.QTextCursor(self.clusterOutput.document())
            cursor.movePosition(QtGui.QTextCursor.MoveOperation.End)
            cursor.block().setUserData(SpotLineData(spot))

        if at_bottom:
            sb.setValue(sb.maximum())

    def _spot_clicked(self, url: QUrl) -> None:
        """Tune to the spot behind a clicked DX line."""
        cmd = parse_spot_href(url.toString())
        if cmd is not None:
            self.message.emit(cmd)

    def set_cluster_spots_level(self) -> None:
        """Store the selected cluster spot visibility level."""
        action = self.sender()
        self.pref["cluster_spots_level"] = action.level
        Preferences.save()

    def _row_at(self, pos) -> dict | None:
        cursor = self.clusterOutput.cursorForPosition(pos)
        data = cursor.block().userData()
        if not isinstance(data, SpotLineData):
            return None
        spot = data.spot
        return self.spots.get_spot(spot.get("callsign", ""), spot.get("freq"))

    def _build_spot_level_menu(self, row: dict | None = None) -> QMenu:
        """Build the right-click menu for the cluster spot level."""
        menu = QMenu(self)
        if row is not None:
            menu.addAction(
                f"Mark {row.get('callsign')}",
                lambda: self.spots.set_marked(
                    row["rowid"],
                    row["callsign"],
                    row["freq"],
                ),
            )
            menu.addSeparator()

        group = QtGui.QActionGroup(menu)
        group.setExclusive(True)
        current = self.pref.get("cluster_spots_level", 0)
        for level, label in SPOTS_LEVEL.items():
            if level >= 4:
                continue
            action = menu.addAction(label, self.set_cluster_spots_level)
            action.level = level
            action.setCheckable(True)
            action.setChecked(level == current)
            group.addAction(action)
        return menu

    def _spot_level_menu(self, pos) -> None:
        """Show the spot level menu at the right-click position."""
        menu = self._build_spot_level_menu(self._row_at(pos))
        menu.exec(self.clusterOutput.mapToGlobal(pos))
        menu.deleteLater()

    def _change_font_size(self, delta: int) -> None:
        font = self.clusterOutput.font()
        size = max(6, min(72, font.pointSize() + delta))
        font.setPointSize(size)
        self.clusterOutput.setFont(font)
        self.pref["cluster_font_size"] = size
        Preferences.save()

    def cluster_connect(self):
        """Connect to the selected cluster."""
        if self.connected is True:
            self.close_cluster()
            return
        entry = cluster_entry(self.pref, self.selected_key)
        self._connection_snapshot = entry
        server = entry["host"]
        port = entry["port"]
        logger.info(f"connecting to dx cluster {server} {port}")
        self.socket.connectToHost(server, port)
        self.login_done = False
        self.test_for_data = self.socket.bytesAvailable
        self.connected = True
        self.selected_cluster.setEnabled(False)
        self._update_title()
        time = datetime.now(UTC).strftime("%H:%M")
        self.append_message(f"[{time}] Connecting.")
        self.connectButton.setText("Connecting")

    def cluster_maybeconnected(self) -> None:
        """Update visual state of the connect button."""
        self.connectButton.setText("Connecting")

    def cluster_socket_error(self) -> None:
        """Oopsie"""
        logger.warning(f"Socket error: {self.socket.errorString()}")

    def _set_disconnected(self) -> None:
        self.connected = False
        self.login_done = False
        self._connection_snapshot = None
        self.connectButton.setText("Connect")
        self.refresh_config()

    def cluster_disconnected(self) -> None:
        """Called when socket is disconnected."""
        self._set_disconnected()
        time = datetime.now(UTC).strftime("%H:%M")
        self.append_message(f"[{time}] Disconnected.")

    def close_cluster(self) -> None:
        """Close socket connection"""
        if self.socket and self.socket.isOpen():
            self.socket.close()
        self._set_disconnected()

    def cluster_send(self, cmd: str) -> None:
        """Send a command to the cluster."""
        self.append_message(f">>> <b>{cmd}</b>")
        tosend = bytes(cmd + "\r\n", encoding="ascii")
        logger.debug(f">>> {cmd}")
        if self.socket and self.socket.isOpen():
            self.socket.write(tosend)

    def cluster_receive(self) -> None:
        """Process waiting bytes"""
        while self.test_for_data():
            data = self.socket.readLine()

            try:  # strip BEL chars from messages, no one wants these
                data = str(data, "utf-8").replace("\x07", "").rstrip()
            except UnicodeDecodeError:
                continue

            logger.debug(f"< {data}")

            if data.startswith("DX de"):
                spot = parse_cluster_spot(data)
                if spot is None:
                    self.append_message(data, self.spot_colors.text)
                else:
                    logger.debug(f"{spot}")
                    stored, info = self.spots.ingest(spot)
                    message, color, level = theme.spot_status(
                        stored, self.spot_colors, info=info
                    )
                    if level >= self.pref.get("cluster_spots_level", 0):
                        self.append_message(data, color, title=message, spot=stored)
                continue

            self.append_message(data)

            if not self.login_done:
                if "ar-cluster" in data.lower():
                    self.clustertype = "ar-cluster"
                if "dxspider" in data.lower():
                    self.clustertype = "dxspider"

                snapshot = self._connection_snapshot or cluster_entry(
                    self.pref, self.selected_key
                )
                if data.lower().startswith(("login:", "call:", "callsign:")):
                    login = snapshot.get("login", "") or self.pref.get("current_op", "")
                    self.cluster_send(login)

                if data.lower().startswith("password:"):
                    self.cluster_send(snapshot.get("password", ""))

                if data.lower().startswith("hello"):
                    self.test_for_data = self.socket.canReadLine
                    self.connectButton.setText("Connected")
                    self.cluster_send(snapshot.get("filter", ""))

                    if self.clustertype == "ar-cluster":
                        self.cluster_send("set dx extension Section")
                        self.cluster_send("set dx mode " + snapshot.get("mode", "OPEN"))
                        self.cluster_send("sh wwv 1")
                    else:
                        self.cluster_send("show/wwv 1")

                    self.login_done = True
                    logger.debug(f"callsign login acknowledged {data}")

            if "BEACON" in data:
                pass

            # wwv data
            # Date        Hour   SFI   A   K Forecast                              Logger
            # 16-Dec-2026   18    93  13   2 No Storms -> No Storms                <AE5E>
            if match := re.search(
                r"(\d{2}-\w{3}-\d{4})\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(.*?)\s+<(\w+)>",
                data,
            ):
                cmd: dict[Any, Any] = {}
                cmd["cmd"] = "SPACEWEATHER"
                cmd["date"] = match.group(1)
                cmd["hour"] = match.group(2)
                cmd["sfi"] = match.group(3)
                cmd["aindex"] = match.group(4)
                cmd["kindex"] = match.group(5)
                cmd["conditions"] = match.group(6).strip()
                cmd["source"] = match.group(7)
                self.message.emit(cmd)

    def input_to_cluster(self):
        data = self.clusterInput.text()
        self.cluster_send(data)
        self.clusterInput.clear()

    def msg_from_main(self, packet):
        """Process messages from the main screen."""

        if packet.get("cmd", "") == "DARKMODE":
            self.spot_colors = theme.get_spot_colors(bool(packet.get("state", False)))
            return
        if packet.get("cmd", "") == "SPOTDX":
            if "callsign" in packet and "freq" in packet:
                dx = packet.get("callsign")
                freq = packet.get("freq")
                spotdx = f"dx {dx} {freq}"
                self.cluster_send(spotdx)

    def closeEvent(self, _event: QtGui.QCloseEvent) -> None:
        """Triggered when instance closes. Cluster connection stays open."""
        if self.parent().main_window_closing is False:
            self.action.setChecked(False)
        self.clusterwindow_closed.emit()
        _event.accept()
