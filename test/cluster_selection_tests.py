"""Cluster window selector, connection snapshots and config refresh."""

import pytest
from PyQt6 import QtGui, QtWidgets

from not1mm.clusterwindow import ClusterWindow
from not1mm.lib.preferences import default_cluster_entry
from not1mm.lib.spots import Spots


@pytest.fixture(scope="module")
def app():
    instance = QtWidgets.QApplication.instance()
    return instance or QtWidgets.QApplication([])


class FakeSocket:
    def __init__(self):
        self.hosts = []
        self.writes = []
        self.closed = False
        self.lines = []
        self.canReadLine = lambda: False

    def connectToHost(self, host, port):
        self.hosts.append((host, port))

    def isOpen(self):
        return not self.closed

    def close(self):
        self.closed = True

    def bytesAvailable(self):
        return 0

    def write(self, data):
        self.writes.append(data)

    def readLine(self):
        return self.lines.pop(0)


def _pref():
    return {
        "current_op": "N0CALL",
        "cluster_font_size": 10,
        "cluster_spots_level": 0,
        "clusters": {
            "nc7j": {
                **default_cluster_entry("NC7J"),
                "host": "nc7j.example",
                "port": 7373,
                "login": "NC",
                "password": "pw",
                "filter": "old filter",
                "mode": "FILTER",
            },
            "local": {
                **default_cluster_entry("Local"),
                "host": "local.example",
                "port": 7000,
                "login": "LOCAL",
            },
        },
    }


def _window(pref, selected_key=None):
    window = ClusterWindow(
        QtGui.QAction("Cluster", None),
        Spots(),
        dark=True,
        pref=pref,
        selected_key=selected_key,
    )
    window.socket = FakeSocket()
    return window


def test_cluster_combo_lists_configured_clusters_and_preserves_selection(app):
    pref = _pref()
    window = _window(pref)
    combo = window.selected_cluster
    assert [combo.itemText(i) for i in range(combo.count())] == ["NC7J", "Local"]
    assert [combo.itemData(i) for i in range(combo.count())] == ["nc7j", "local"]
    assert combo.currentData() == "nc7j"
    assert combo.isEnabled()
    assert window.windowTitle() == "Cluster: NC7J"
    assert window.connected is False

    combo.setCurrentIndex(1)
    assert window.selected_key == "local"
    assert window.windowTitle() == "Cluster: Local"

    pref["clusters"]["local"]["name"] = "Local Renamed"
    pref["clusters"]["new"] = default_cluster_entry("New Cluster")
    del pref["clusters"]["nc7j"]
    window.refresh_config()
    assert window.selected_key == "local"
    assert window.windowTitle() == "Cluster: Local Renamed"
    assert [
        window.selected_cluster.itemText(i)
        for i in range(window.selected_cluster.count())
    ] == [
        "Local Renamed",
        "New Cluster",
    ]
    window.deleteLater()


def test_connect_uses_snapshot_and_disables_combo_until_disconnect(app):
    pref = _pref()
    window = _window(pref)
    socket = window.socket

    window.cluster_connect()
    assert window.connected is True
    assert window.selected_cluster.isEnabled() is False
    assert socket.hosts == [("nc7j.example", 7373)]
    assert window.windowTitle() == "Cluster: NC7J"
    assert window._connection_snapshot["login"] == "NC"

    pref["clusters"]["nc7j"]["name"] = "Renamed While Connected"
    pref["clusters"]["nc7j"]["host"] = "changed.example"
    pref["clusters"]["nc7j"]["login"] = "NEW"
    pref["clusters"]["nc7j"]["password"] = "newpw"
    pref["clusters"]["nc7j"]["filter"] = "new filter"
    pref["clusters"]["nc7j"]["mode"] = "OPEN"
    window.refresh_config()
    assert window.connected is True
    assert window.selected_cluster.isEnabled() is False
    assert window.selected_key == "nc7j"
    assert window.windowTitle() == "Cluster: NC7J"

    socket.lines = [
        b"ar-cluster\r\n",
        b"login:\r\n",
        b"password:\r\n",
        b"hello\r\n",
    ]
    window.test_for_data = lambda: bool(socket.lines)
    window.cluster_receive()
    assert b"NC\r\n" in socket.writes
    assert b"pw\r\n" in socket.writes
    assert b"old filter\r\n" in socket.writes
    assert b"set dx mode FILTER\r\n" in socket.writes
    assert socket.hosts == [("nc7j.example", 7373)]

    window.cluster_connect()
    assert window.connected is False
    assert window.selected_cluster.isEnabled() is True
    assert socket.closed is True
    window.deleteLater()


def test_removed_connected_cluster_falls_back_after_disconnect(app):
    pref = _pref()
    window = _window(pref)
    window.cluster_connect()
    del pref["clusters"]["nc7j"]

    window.refresh_config()
    assert window.connected is True
    assert window.selected_key == "nc7j"
    assert window.selected_cluster.currentText() == "NC7J"
    assert window.selected_cluster.isEnabled() is False
    assert window.windowTitle() == "Cluster: NC7J"

    window.cluster_disconnected()
    assert window.connected is False
    assert window.selected_cluster.isEnabled() is True
    assert window.selected_key == "local"
    assert window.selected_cluster.currentText() == "Local"
    assert window.windowTitle() == "Cluster: Local"
    window.deleteLater()


def test_disconnected_refresh_keeps_default_when_none_configured(app):
    pref = {}
    window = _window(pref)
    assert window.selected_key == "cluster-1"
    assert window.selected_cluster.count() == 1
    assert window.selected_cluster.currentText() == "Cluster 1"
    assert window.windowTitle() == "Cluster: cluster-1"
    window.deleteLater()
