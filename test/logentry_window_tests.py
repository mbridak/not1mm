"""Standalone LogEntryWindow preparation (Step 2.1)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PyQt6 import QtCore, QtWidgets

from not1mm import fsutils
from not1mm.__main__ import MainWindow
from not1mm.lib.i18n import load_ui
from not1mm.logentry import LogEntryWindow


class Host(QtWidgets.QMainWindow):
    pref = {}
    fontfamily = "JetBrains Mono"
    launch_log_entry_window = MainWindow.launch_log_entry_window
    _log_entry_visibility_changed = MainWindow._log_entry_visibility_changed


@pytest.fixture(scope="module")
def app():
    instance = QtWidgets.QApplication.instance()
    return instance or QtWidgets.QApplication([])


def _host(pref):
    return SimpleNamespace(
        pref=pref,
        _radio_display_name=lambda: "Main Rig",
    )


def test_logentry_window_loads_ui_and_builds_fields(app):
    pref = {"bands": ["20m", "40m"]}
    window = LogEntryWindow(_host(pref))

    assert window.objectName() == "log-entry-window"
    assert window.windowTitle() == "Log Entry"
    assert window.log_entry.view is window
    assert window.log_entry.fields.callsign is window.log_entry.callsign
    assert window.CallSignText is window.log_entry.callsign
    assert window._ui.CallSignText is window.log_entry.callsign
    assert (
        window.findChild(QtWidgets.QLineEdit, "CallSignText")
        is window.log_entry.callsign
    )
    assert window.dockWidgetContents.layout() is window.verticalLayout
    assert (
        window.findChild(QtWidgets.QLabel, "CallSignInfoLabel")
        is window.log_entry.fields.callsign_info_label
    )
    assert (
        window.dockWidgetContents.sizePolicy().verticalPolicy()
        == QtWidgets.QSizePolicy.Policy.Fixed
    )
    assert window.findChild(QtWidgets.QWidget, "layoutWidget") is None
    assert isinstance(window.dx_entity, QtWidgets.QLabel)
    assert not hasattr(window, "vfo_label")
    assert window.findChild(QtWidgets.QLabel, "vfo_label") is None
    assert not hasattr(window, "system_message")
    assert window.findChild(QtWidgets.QLabel, "system_message") is None
    assert not hasattr(window, "score")
    assert window.findChild(QtWidgets.QLabel, "score") is None
    assert window.radioButton_run is not None
    assert window.cw_speed is not None
    assert window.log_entry.fkey_widgets["F1"] is window.F1
    assert window.bandModePanel.layout() is not None
    assert window.band_mode_selector.parentWidget() is window.bandModePanel
    assert window.band_mode_selector.columns() == ("CW", "SSB")
    assert window.band_mode_selector.button_for("CW", "20m") is not None
    assert window.band_mode_selector.button_for("CW", "40m") is not None
    assert window.band_mode_selector.button_for("CW", "80m") is None
    features = window.features()
    assert features & QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetClosable
    assert features & QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetFloatable
    assert features & QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetMovable
    window.deleteLater()


def test_logentry_window_title_tracks_vfo_label_and_retranslation(app):
    window = LogEntryWindow(_host({}))

    window.log_entry._update_vfo_label(
        SimpleNamespace(label="VFO A", freq=14032000, mode="CW")
    )
    assert window.windowTitle() == "Log Entry - Main Rig · VFO A · 14032.0 · CW"

    window.retranslate()
    assert window.windowTitle() == "Log Entry - Main Rig · VFO A · 14032.0 · CW"

    window.log_entry._update_vfo_label(None)
    assert window.windowTitle() == "Log Entry"
    window.deleteLater()


def test_logentry_window_applies_entry_preferences(app):
    pref = {
        "bands": ["20m", "40m"],
        "run_state": True,
        "cw_macros": True,
        "command_buttons": True,
        "auto_cq_interval": "7",
        "use_call_history": True,
        "esm_cq": "F1",
    }
    window = LogEntryWindow(_host(pref))

    window.apply_preferences()

    assert window.radioButton_run.isChecked() is True
    assert window.radioButton_sp.isChecked() is False
    assert window.log_entry.auto_cq_delay == 7000
    selector = window.band_mode_selector
    assert selector.button_for("CW", "20m") is not None
    assert selector.button_for("CW", "40m") is not None
    assert selector.button_for("CW", "80m") is None
    assert not window.Button_Row1.isHidden()
    assert not window.Button_Row2.isHidden()
    assert not window.Command_Buttons.isHidden()
    assert not window.history_info.isHidden()
    assert window.log_entry.esm_dict["CQ"] is window.F1

    pref["cw_macros"] = False
    pref["command_buttons"] = False
    pref["use_call_history"] = False
    pref["bands"] = ["40m"]
    window.apply_preferences()

    assert window.Button_Row1.isHidden()
    assert window.Button_Row2.isHidden()
    assert window.Command_Buttons.isHidden()
    assert window.history_info.isHidden()
    assert selector.button_for("CW", "20m") is None
    assert selector.button_for("CW", "40m") is not None
    window.deleteLater()


def test_main_ui_has_status_bar_free_docks_and_log_entry_action(app):
    host = Host()
    host.pref = {}
    load_ui(host, fsutils.APP_DATA_PATH / "main.ui")
    MainWindow._init_status_bar(host)
    MainWindow._init_log_entry(host)
    MainWindow._configure_docking(host)

    central = host.centralWidget()
    assert central is not None
    assert central.objectName() == "centralwidget"
    assert host.findChild(QtWidgets.QWidget, "centralwidget") is central
    assert central.sizePolicy().verticalPolicy() == QtWidgets.QSizePolicy.Policy.Fixed
    bars = host.findChildren(QtWidgets.QStatusBar)
    assert len(bars) == 1
    bar = bars[0]
    assert bar.objectName() == "statusbar"
    assert bar is host.statusbar
    assert bar.parentWidget() is central
    assert not hasattr(host, "system_message")
    assert host.findChild(QtWidgets.QLabel, "system_message") is None
    assert bar.currentMessage() == "Good DX!"
    assert "rgb(246, 10, 10)" in bar.styleSheet()
    assert "bold" in bar.styleSheet()
    assert host.score.parentWidget() is bar
    assert host.actionLog_Entry in host.menuWindow.actions()
    assert host.actionLog_Entry.isChecked() is True
    assert (
        host.dockWidgetArea(host.log_entry_window)
        == QtCore.Qt.DockWidgetArea.TopDockWidgetArea
    )
    assert host.corner(QtCore.Qt.Corner.TopLeftCorner) == (
        QtCore.Qt.DockWidgetArea.LeftDockWidgetArea
    )
    assert host.corner(QtCore.Qt.Corner.TopRightCorner) == (
        QtCore.Qt.DockWidgetArea.RightDockWidgetArea
    )
    allowed = (
        QtCore.Qt.DockWidgetArea.TopDockWidgetArea
        | QtCore.Qt.DockWidgetArea.LeftDockWidgetArea
        | QtCore.Qt.DockWidgetArea.RightDockWidgetArea
    )
    assert host.log_entry_window.allowedAreas() == allowed
    assert len(host.findChildren(LogEntryWindow)) == 1
    options = host.dockOptions()
    assert options & QtWidgets.QMainWindow.DockOption.AllowNestedDocks
    assert options & QtWidgets.QMainWindow.DockOption.AllowTabbedDocks

    host.actionLog_Entry.setChecked(False)
    host.launch_log_entry_window()
    assert host.log_entry_window.isHidden() is True

    host.actionLog_Entry.setChecked(True)
    host.launch_log_entry_window()
    assert host.log_entry_window.isHidden() is False
    host.deleteLater()
