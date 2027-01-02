#!/usr/bin/env python3
"""
not1mm Contest logger
Email: michael.bridak@gmail.com
GPL V3
Purpose: Provides main logging window and a crap ton more.
"""

import datetime
import locale
import logging
import os
import queue
import signal
import socket
import sys
import time
import typing
import uuid
from dataclasses import replace
from json import loads
from json.decoder import JSONDecodeError
from logging.handlers import RotatingFileHandler
from pathlib import Path

import notctyparser

if sys.platform == "darwin":
    try:
        from Foundation import NSBundle

        bundle = NSBundle.mainBundle()
        if bundle:
            info = bundle.localizedInfoDictionary() or bundle.infoDictionary()
            if info:
                info["CFBundleName"] = "Not1MM"
    except ImportError:
        pass


from PyQt6 import QtCore, QtGui, QtNetwork, QtWidgets
from PyQt6.QtCore import (
    PYQT_VERSION_STR,
    QT_VERSION_STR,
    QCoreApplication,
    QDir,
    QEvent,
    QSettings,
    Qt,
    QThread,
    pyqtSlot,
)
from PyQt6.QtGui import (
    QCloseEvent,
    QColor,
    QColorConstants,
    QFont,
    QFontDatabase,
    QIcon,
    QKeyEvent,
    QKeySequence,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLineEdit,
    QSplashScreen,
    QSystemTrayIcon,
)

import not1mm.actions
from not1mm import fsutils
from not1mm.bandmap import BandMapWindow
from not1mm.chat import ChatWindow
from not1mm.checkwindow import CheckWindow
from not1mm.clusterwindow import ClusterWindow
from not1mm.multiplierwindow import MultiplierWindow
from not1mm.spotlistwindow import SpotListWindow
from not1mm.lib import catppuccin, contact_info, plugin_common, theme
from not1mm.lib.about import About
from not1mm.lib.contest import (
    FALLBACK_BASENAME,
    contest_basename_for_display,
    contest_label_for_basename,
    contest_metadata,
    load_contest,
)
from not1mm.lib.cwinterface import CW
from not1mm.lib.database import DataBase
from not1mm.lib.edit_macro import Macros
from not1mm.lib.edit_rove import Rove
from not1mm.lib.edit_station import EditStation
from not1mm.lib.fields import binding_contexts
from not1mm.lib.fldigi_sendstring import FlDigi_Comm
from not1mm.lib.ft8_watcher import FT8Watcher
from not1mm.lib.ham_utility import (
    bearing,
    calculate_wpx_prefix,
    distance,
    fakefreq,
    get_logged_band,
    getband,
    reciprocal,
)
from not1mm.lib.i18n import (
    available_languages,
    install_language,
    load_ui,
    retranslate_all,
)
from not1mm.lib.modes import adif_mode_pair, normalize_mode
from not1mm.lib.multicast import Multicast
from not1mm.lib.n1mm import N1MM
from not1mm.lib.new_contest import NewContest
from not1mm.lib.preferences import (
    Preferences,
    SECTION_RADIOS,
    get_entries,
    radio_display_name,
    radio_entry,
    resolve_radio_key,
    resolve_rotator_key,
    vfo_memory_key,
)
from not1mm.lib.select_contest import SelectContest
from not1mm.lib.settings import Settings
from not1mm.lib.spots import Spots
from not1mm.lib.super_check_partial import SCP
from not1mm.lib.version import __version__
from not1mm.lib.versiontest import VersionTest
from not1mm.logentry import LogEntryWindow
from not1mm.logwindow import LogWindow
from not1mm.lookupservice import LookupService
from not1mm.radio import Radio
from not1mm.ratewindow import RateWindow
from not1mm.rotator import RotatorWindow
from not1mm.rtc_service import RTCService
from not1mm.statistics import StatsWindow
from not1mm.vfo import VfoWindow
from not1mm.voice_keying import Voice, has_output_device

poll_time = datetime.datetime.now(tz=datetime.UTC)


class _RadioStateFallback:
    """Stable legacy radio_state view until the radio discovers a VFO."""

    def __init__(self) -> None:
        self._values = {"vfoa": 0, "mode": "", "bw": 0, "online": False}

    def __getitem__(self, key: str):
        if key == "band":
            return getband(str(self._values["vfoa"]))
        if key == "logged_band":
            return get_logged_band(str(self._values["vfoa"]))
        if key == "freq":
            return self._values["vfoa"]
        if key in self._values:
            return self._values[key]
        raise KeyError(key)

    def get(self, key: str, default=None):
        try:
            return self[key]
        except KeyError:
            return default

    def __setitem__(self, key: str, value) -> None:
        if key == "freq":
            key = "vfoa"
        if key in self._values:
            self._values[key] = value
        elif key in ("band", "logged_band"):
            return
        else:
            raise KeyError(key)

    def __contains__(self, key: object) -> bool:
        return key in ("vfoa", "freq", "mode", "bw", "band", "logged_band", "online")


class MainWindow(QtWidgets.QMainWindow):
    """
    The main window
    """

    ctyfile: typing.ClassVar = {}
    contest = None
    contest_settings: typing.ClassVar = {}
    pref: typing.ClassVar = {}
    station: typing.ClassVar = {}
    spaceweather = ""
    current_mode = ""
    cw = None
    about_dialog = None
    settings_dialog = None
    edit_keys_dialog = None
    contest_dialog = None
    configuration_dialog = None
    dbname = fsutils.USER_DATA_PATH, "/ham.db"
    _bound_vfo = None
    _active_vfo_band = None
    band_memory_key: typing.ClassVar = {}
    text_color = QColorConstants.Black
    current_palette = None
    spot_colors = None
    use_esm = False
    use_call_history = False
    # The radio poll can read cq_freq before __init__ sets it.
    cq_freq = None
    # Call of the bandmap spot near the VFO, space on empty callsign takes it.
    spot_near = ""
    # Starts false and is set true when runtime output-device checks succeed.
    voice_output_available = False

    # Log entry controller and dock window.
    log_entry = None
    log_entry_window = None

    @property
    def radio_state(self):
        """Legacy mapping view of the currently selected VFO."""
        radio = self.__dict__.get("rig_control")
        if radio is not None:
            active = getattr(radio, "active_vfo", None)
            if active is not None:
                return active
        fallback = self.__dict__.get("_radio_state_fallback")
        if fallback is None:
            fallback = _RadioStateFallback()
            self.__dict__["_radio_state_fallback"] = fallback
        return fallback

    voice_thread = QThread()
    rtc_thread = QThread()

    main_window_closing = False
    rig_control = None
    active_radio_key = None
    _radio_signature = None
    _cw_signature = None
    log_window = None
    check_window = None
    bandmap_window = None
    spotlist_window = None
    cluster_window = None
    vfo_window = None
    rate_window = None
    statistics_window = None
    dxcc_window = None
    zone_window = None
    multiplier_window = None
    rotator_window = None
    settings = None
    lookup_service = None
    fldigi_util = None
    rtc_service = None
    rtc_interval = 2
    rtc_user = ""
    rtc_url = ""
    rtc_pass = ""

    previous_language = "en_US"

    server_commands: typing.ClassVar = []

    def debug_logging_triggered(self):
        """The callback for the per-module debugging menu actions"""
        action = self.sender()
        level = logging.DEBUG if action.isChecked() else logging.NOTSET
        action.logger.setLevel(level)

    def _init_status_bar(self) -> None:
        """Configure the natively nested status bar from main.ui.

        Qt Designer cannot create a QStatusBar, but it preserves the nested
        QStatusBar in main.ui when loading and saving.  Use that widget
        directly instead of QMainWindow.statusBar(): the central widget owns
        the status bar here, so statusBar() would create a second, separate
        status bar.  Qt's .ui loader also creates the score label but leaves
        it for us to add as a permanent status-bar widget.
        """
        bar = self.statusbar
        bar.setSizeGripEnabled(False)
        bar.addPermanentWidget(self.score)
        bar.showMessage(self.tr("Good DX!"), 300_000)

    def _configure_docking(self) -> None:
        """Allow docking above and beside the central status strip.

        The top corners belong to the left/right dock areas so side docks can
        use the full window height instead of being limited to the height of
        the central status bar.  Bottom docking is not offered.

        +---------+--------------------------+---------+
        |         |       top dock           |         |
        |  left   |                          |  right  |
        |  dock   +--------------------------+  dock   |
        |         |  status strip (central)  |         |
        +---------+--------------------------+---------+
        """
        self.setCorner(Qt.Corner.TopLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea)
        self.setCorner(Qt.Corner.TopRightCorner, Qt.DockWidgetArea.RightDockWidgetArea)
        allowed = (
            Qt.DockWidgetArea.TopDockWidgetArea
            | Qt.DockWidgetArea.LeftDockWidgetArea
            | Qt.DockWidgetArea.RightDockWidgetArea
        )
        for dock in self.findChildren(QtWidgets.QDockWidget):
            dock.setAllowedAreas(allowed)

    def _init_log_entry(self) -> None:
        """Create the dockable Log Entry window and attach it to this window."""
        self.log_entry_window = LogEntryWindow(self)
        self.log_entry = self.log_entry_window.log_entry
        self.addDockWidget(Qt.DockWidgetArea.TopDockWidgetArea, self.log_entry_window)
        self.log_entry_window.show()
        action = getattr(self, "actionLog_Entry", None)
        if action is not None:
            action.setChecked(True)
            action.triggered.connect(self.launch_log_entry_window)
            self.log_entry_window.visibilityChanged.connect(
                self._log_entry_visibility_changed
            )

    def __init__(self):
        super().__init__()
        logger.info("MainWindow: __init__")

        self.fontfamily = self.load_fonts_from_dir(os.fspath(fsutils.APP_DATA_PATH))
        load_ui(self, fsutils.APP_DATA_PATH / "main.ui")
        self._init_status_bar()
        self._init_log_entry()

        # Add menu actions to enable debugging per module
        for name in sorted(logging.root.manager.loggerDict):
            if not name.startswith("not1mm"):
                continue
            action = self.menuDebug.addAction(name, self.debug_logging_triggered)
            action.setCheckable(True)
            action.logger = logging.getLogger(name)  # store logger for callback

        # Fields are built by _init_log_entry() from the contest's declaration;
        # the row is rebuilt when a contest with different boxes is loaded.
        self.tray_icon = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            print("System tray not available for this system")
        else:
            self.tray_icon = QSystemTrayIcon()
            self.tray_icon.setIcon(
                QIcon(str(fsutils.APP_DATA_PATH / "k6gte.not1mm-32.png"))
            )
            self.tray_icon.setVisible(True)

        self.macros = Macros(self)

        if sys.platform == "darwin":
            QApplication.setStyle("Fusion")
            def_font_size = 13

            QApplication.instance().setFont(
                QFont(self.fontfamily, 12, QFont.Weight.Thin)
            )
            for fkey in self.log_entry.fkey_widgets.values():
                fkey.setFont(QFont(self.fontfamily, def_font_size, QFont.Weight.Thin))
            self.log_entry.radioButton_run.setFont(
                QFont(self.fontfamily, def_font_size, QFont.Weight.Thin)
            )
            self.log_entry.radioButton_sp.setFont(
                QFont(self.fontfamily, def_font_size, QFont.Weight.Thin)
            )
            self.log_entry.cw_speed.setFont(
                QFont(self.fontfamily, def_font_size, QFont.Weight.Thin)
            )
            self.log_entry.fields.apply_font(self.fontfamily, def_font_size, 20)
            self.log_entry.heading_distance.setFont(
                QFont(self.fontfamily, def_font_size, QFont.Weight.Thin)
            )
            self.log_entry.history_info.setFont(
                QFont(self.fontfamily, def_font_size, QFont.Weight.Thin)
            )
            self.log_entry.dx_entity.setFont(
                QFont(self.fontfamily, def_font_size, QFont.Weight.Thin)
            )
            self.score.setFont(QFont(self.fontfamily, def_font_size, QFont.Weight.Thin))

            self.log_entry.dupe_indicator.setFont(
                QFont(self.fontfamily, 20, QFont.Weight.Thin)
            )

        self.log_entry.set_call_history_visible(False)
        QApplication.instance().focusObjectChanged.connect(self.on_focus_changed)
        QApplication.instance().styleHints().colorSchemeChanged.connect(
            self.dark_watcher
        )
        self.dark_watcher(QApplication.instance().styleHints().colorScheme())
        self.udp_fifo = queue.Queue()
        self.server_message_watch_timer = QtCore.QTimer()
        self.server_message_watch_timer.timeout.connect(self.check_udp_queue)
        self.server_message_watch_timer.start(1000)
        self.utc_clock = QtWidgets.QLabel()
        self.utc_clock.setFont(QFont(self.fontfamily, 11))
        self.utc_clock.setContentsMargins(0, 0, 6, 0)
        # macOS shows the menu bar outside the window. Put the clock in the
        # entry row there. Other systems show it in the menu bar corner.
        if sys.platform == "darwin":
            self.utc_clock.setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop
            )
            self.statusbar.addPermanentWidget(self.utc_clock)
        else:
            self.menuBar().setCornerWidget(self.utc_clock, Qt.Corner.TopRightCorner)
        self.utc_clock_timer = QtCore.QTimer()
        self.utc_clock_timer.setSingleShot(True)
        self.utc_clock_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.utc_clock_timer.timeout.connect(self.update_utc_clock)
        self.update_utc_clock()
        self.n1mm = N1MM()
        self.server_channel = Multicast(
            multicast_group="239.1.1.1", multicast_port=2239, interface_ip="0.0.0.0"
        )
        self.server_channel.ready_read_connect(self.server_message)
        self.ft8 = FT8Watcher()
        self.ft8.set_callback(None)
        self.mscp = SCP(fsutils.APP_DATA_PATH)
        self.log_entry.next_field = self.log_entry.fields.last_edit()
        self.log_entry._show_contact_status(None)

        self.actionCW_Macros.triggered.connect(self.cw_macros_state_changed)
        self.actionCommand_Buttons_2.triggered.connect(
            self.command_buttons_state_change
        )
        self.actionLog_Window.triggered.connect(self.launch_log_window)
        self.actionBandmap.triggered.connect(self.launch_bandmap_window)
        self.actionSpot_List.triggered.connect(self.launch_spotlist_window)
        self.actionCluster.triggered.connect(self.launch_cluster_window)
        self.actionCheck_Window.triggered.connect(self.launch_check_window)
        self.actionRate_Window.triggered.connect(self.launch_rate_window)
        self.actionStatistics.triggered.connect(self.launch_stats_window)
        self.actionGroup_Chat.triggered.connect(self.launch_chat_window)
        self.actionVFO.triggered.connect(self.launch_vfo)
        self.actionDXCC.triggered.connect(self.launch_dxcc_window)
        self.actionZone.triggered.connect(self.launch_zone_window)
        self.actionRotator.triggered.connect(self.launch_rotator_window)
        self.actionRecalculate_Mults.triggered.connect(self.recalculate_mults)
        self.actionMark_Contacts_Dirty.triggered.connect(self.mark_all_dirty)
        self.actionSynchronize_VFOs.triggered.connect(self.synchronize_vfos_triggered)
        self.actionLoad_Call_History_File.triggered.connect(self.load_call_history)

        self.actionGenerate_Cabrillo_ASCII.triggered.connect(
            lambda x: self.generate_cabrillo("ascii")
        )
        self.actionGenerate_Cabrillo_UTF8.triggered.connect(
            lambda x: self.generate_cabrillo("utf-8")
        )
        self.actionGenerate_ADIF.triggered.connect(self.generate_adif)
        self.actionGenerate_EDI.triggered.connect(self.generate_edi)
        self.actionImport_ADIF.triggered.connect(self.import_adif)

        self.actionConfiguration_Settings.triggered.connect(
            self.edit_configuration_settings
        )
        self.actionStationSettings.triggered.connect(self.edit_station_settings)

        self.actionNew_Contest.triggered.connect(self.new_contest_dialog)
        self.actionOpen_Contest.triggered.connect(self.open_contest)
        self.actionEdit_Current_Contest.triggered.connect(self.edit_contest)

        self.actionNew_Database.triggered.connect(self.new_database)
        self.actionOpen_Database.triggered.connect(self.open_database)

        self.actionEdit_Macros.triggered.connect(self.macros.edit_macro_file)

        self.actionAbout.triggered.connect(self.show_about_dialog)
        self.actionHotKeys.triggered.connect(
            lambda x: not1mm.actions.SHOW_HOTKEYS(self, self.log_entry)
        )
        self.actionEdit_Keys.triggered.connect(
            lambda x: not1mm.actions.EDIT_KEYS(self, self.log_entry)
        )
        self.actionHelp.triggered.connect(self.show_help_dialog)
        self.actionUpdate_CTY.triggered.connect(self.check_for_new_cty)
        self.actionUpdate_MASTER_SCP.triggered.connect(self.update_masterscp)
        self.actionQuit.triggered.connect(self.quit_app)

        self.score.setText("0")

        self.log_entry.set_rst("59")
        icon_path = fsutils.APP_DATA_PATH
        self.greendot = QtGui.QPixmap(str(icon_path / "greendot.png"))
        self.reddot = QtGui.QPixmap(str(icon_path / "reddot.png"))
        self.redserver = QtGui.QPixmap(str(icon_path / "cloud_red.png"))
        self.greenserver = QtGui.QPixmap(str(icon_path / "cloud_green.png"))
        self.blueserver = QtGui.QPixmap(str(icon_path / "cloud_blue.png"))
        self.greyserver = QtGui.QPixmap(str(icon_path / "cloud_grey.png"))
        self.log_entry.leftdot.setPixmap(self.greendot)
        self.log_entry.rightdot.setPixmap(self.reddot)

        self.radio_grey = QtGui.QPixmap(str(icon_path / "radio_grey.png"))
        self.radio_red = QtGui.QPixmap(str(icon_path / "radio_red.png"))
        self.radio_green = QtGui.QPixmap(str(icon_path / "radio_green.png"))
        self.log_entry.radio_icon.setPixmap(self.radio_grey)

        if sys.platform == "darwin":
            self.setWindowIcon(QIcon(f"{fsutils.APP_DATA_PATH}/macosicon.png"))
        else:
            self.setWindowIcon(QIcon(f"{fsutils.APP_DATA_PATH}/k6gte.not1mm-32.png"))
        # self.setWindowIcon(QIcon(str(fsutils.APP_DATA_PATH / "k6gte.not1mm-32.png")))

        try:
            with open(
                fsutils.APP_DATA_PATH / "cty.json", "rt", encoding="utf-8"
            ) as c_file:
                self.ctyfile = loads(c_file.read())
        except (OSError, JSONDecodeError, TypeError):
            logger.critical("There was an error parsing the BigCity file.")
            self.show_message_box(
                "There ws an error parsing the BigCity file.", blocking=False
            )

        self.pref = Preferences.load()

        # Migrate legacy short-form band names ("160") to ADIF form ("160m")
        # so band lookups work.
        # If anything actually changed, write the new format to disk so the
        # legacy form never reappears on subsequent loads.
        _original_bands = self.pref.get("bands", [])
        _migrated_bands = [f"{b}m" if b.isdigit() else b for b in _original_bands]
        if _migrated_bands != _original_bands:
            self.pref["bands"] = _migrated_bands
            Preferences.save()

        self.radio_housekeeping_timer = QtCore.QTimer(self)
        self.radio_housekeeping_timer.timeout.connect(self._radio_housekeeping)
        self.radio_housekeeping_timer.start(
            max(50, int(self._active_radio_entry()["poll_interval"]))
        )
        self.apply_preferences()

        self.lookup_service = LookupService()
        self.lookup_service.message.connect(self.dockwidget_message)
        self.lookup_service.hide()

        self.server_seen = datetime.datetime.now(tz=datetime.UTC)

        self.voice_process = Voice()
        self.voice_process.moveToThread(self.voice_thread)
        self.voice_thread.started.connect(self.voice_process.run)
        self.voice_thread.finished.connect(self.voice_process.deleteLater)
        self.voice_process.ptt_on.connect(self.ptt_on)
        self.voice_process.ptt_off.connect(self.ptt_off)
        self.voice_process.data_path = fsutils.USER_DATA_PATH
        self.voice_process.sounddevice = self._radio_sound_output()
        self.voice_thread.start()

        self.station = self.database.fetch_station()
        if self.station is None:
            self.station = {}
            self.edit_station_settings()
            self.station = self.database.fetch_station()
            if self.station is None:
                self.station = {}
        self.station_info = {}
        self.refresh_station_info()
        if self.rotator_window is not None:
            self.rotator_window.set_mygrid(self.station.get("GridSquare", ""))
        self.log_entry.contact = self.database.empty_contact.copy()
        self.log_entry.previous_contact = (
            self.log_entry.contact
        )  # Keep previous contact, if any, so we can spot it.
        self.make_op_dir()
        self.cq_freq = None

        logger.debug(f"{QT_VERSION_STR=} {PYQT_VERSION_STR=}")
        x = PYQT_VERSION_STR.split(".")
        old_Qt = True
        # test if pyqt version is at least 6.8
        if len(x) == 1:
            if int(x[0]) > 6:
                old_Qt = False
        elif len(x) >= 2 and int(x[0]) >= 6 and int(x[1]) >= 8:
            old_Qt = False

        # Featureset for wayland if pyqt is older than 6.8
        dockfeatures = (
            QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetClosable
            | QtWidgets.QDockWidget.DockWidgetFeature.DockWidgetMovable
        )

        self.spots = Spots(self)
        self.spots.start_aging()

        self.bandmap_window = BandMapWindow(
            self.actionBandmap, self.spots, dark=theme.is_it_dark()
        )
        self.bandmap_window.setObjectName("bandmap-window")
        if os.environ.get("WAYLAND_DISPLAY") and old_Qt is True:
            self.bandmap_window.setFeatures(dockfeatures)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.bandmap_window)
        self.bandmap_window.hide()
        self.bandmap_window.message.connect(self.dockwidget_message)
        self.bandmap_window.bandmapwindow_closed.connect(self.launch_bandmap_window)

        self.check_window = CheckWindow(self.actionCheck_Window)
        self.check_window.setObjectName("check-window")
        if os.environ.get("WAYLAND_DISPLAY") and old_Qt is True:
            self.check_window.setFeatures(dockfeatures)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.check_window)
        self.check_window.hide()
        self.check_window.message.connect(self.dockwidget_message)
        self.check_window.checkwindow_closed.connect(self.launch_check_window)

        self.rate_window = RateWindow(self.actionRate_Window)
        self.rate_window.setObjectName("rate-window")
        if os.environ.get("WAYLAND_DISPLAY") and old_Qt is True:
            self.rate_window.setFeatures(dockfeatures)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.rate_window)
        self.rate_window.hide()
        self.rate_window.message.connect(self.dockwidget_message)
        self.rate_window.ratewindow_closed.connect(self.launch_rate_window)

        self.statistics_window = StatsWindow(self.actionStatistics, self)
        self.statistics_window.setObjectName("statistics-window")
        if os.environ.get("WAYLAND_DISPLAY") and old_Qt is True:
            self.statistics_window.setFeatures(dockfeatures)
        self.addDockWidget(
            Qt.DockWidgetArea.RightDockWidgetArea, self.statistics_window
        )
        self.statistics_window.hide()
        self.statistics_window.message.connect(self.dockwidget_message)
        self.statistics_window.statisticswindow_closed.connect(self.launch_stats_window)

        self.chat_window = ChatWindow(self.actionGroup_Chat)
        self.chat_window.setObjectName("chat-window")
        if os.environ.get("WAYLAND_DISPLAY") and old_Qt is True:
            self.chat_window.setFeatures(dockfeatures)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.chat_window)
        self.chat_window.hide()
        self.chat_window.message.connect(self.dockwidget_message)
        self.chat_window.chatwindow_closed.connect(self.launch_chat_window)

        self.dxcc_window = MultiplierWindow(
            self.actionDXCC, self, slot_keys=("CountryPrefix",)
        )
        self.dxcc_window.setObjectName("dxcc-window")
        if os.environ.get("WAYLAND_DISPLAY") and old_Qt is True:
            self.dxcc_window.setFeatures(dockfeatures)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dxcc_window)
        self.dxcc_window.hide()
        self.dxcc_window.message.connect(self.dockwidget_message)
        self.dxcc_window.multiplierwindow_closed.connect(self.launch_dxcc_window)

        self.zone_window = MultiplierWindow(
            self.actionZone, self, slot_keys=("CQZONE", "IARUZONE")
        )
        self.zone_window.setObjectName("zone-window")
        if os.environ.get("WAYLAND_DISPLAY") and old_Qt is True:
            self.zone_window.setFeatures(dockfeatures)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.zone_window)
        self.zone_window.hide()
        self.zone_window.message.connect(self.dockwidget_message)
        self.zone_window.multiplierwindow_closed.connect(self.launch_zone_window)

        self.multiplier_window = MultiplierWindow(self.actionMultipliers, self)
        if os.environ.get("WAYLAND_DISPLAY") and old_Qt is True:
            self.multiplier_window.setFeatures(dockfeatures)
        self.addDockWidget(
            Qt.DockWidgetArea.RightDockWidgetArea, self.multiplier_window
        )
        self.multiplier_window.hide()
        self.multiplier_window.message.connect(self.dockwidget_message)
        self.actionMultipliers.triggered.connect(
            self.multiplier_window.toggle_visibility
        )
        self.multiplier_window.multiplierwindow_closed.connect(
            self.multiplier_window.toggle_visibility
        )

        self.rotator_window = RotatorWindow(
            self.actionRotator,
            self.pref,
        )

        self.rotator_window.setObjectName("rotator-window")
        if os.environ.get("WAYLAND_DISPLAY") and old_Qt is True:
            self.rotator_window.setFeatures(dockfeatures)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.rotator_window)
        self.rotator_window.hide()
        self.rotator_window.message.connect(self.dockwidget_message)
        self.rotator_window.set_mygrid(self.station.get("GridSquare", ""))
        self.rotator_window.rotatorwindow_closed.connect(self.launch_rotator_window)

        self.vfo_window = VfoWindow(self.actionVFO, self.rig_control)
        self.vfo_window.setObjectName("vfo-window")
        if os.environ.get("WAYLAND_DISPLAY") and old_Qt is True:
            self.vfo_window.setFeatures(dockfeatures)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.vfo_window)
        self.vfo_window.hide()
        self.vfo_window.vfowindow_closed.connect(self.launch_vfo)

        self.log_window = LogWindow(self.actionLog_Window)
        self.log_window.setObjectName("log-window")
        if os.environ.get("WAYLAND_DISPLAY") and old_Qt is True:
            self.log_window.setFeatures(dockfeatures)
        self.addDockWidget(Qt.DockWidgetArea.TopDockWidgetArea, self.log_window)
        self.log_window.hide()
        self.log_window.message.connect(self.dockwidget_message)
        self.log_window.logwindow_closed.connect(self.launch_log_window)

        self.cluster_window = ClusterWindow(
            self.actionCluster,
            spots=self.spots,
            dark=theme.is_it_dark(),
            pref=self.pref,
        )
        self.cluster_window.setObjectName("cluster-window")
        if os.environ.get("WAYLAND_DISPLAY") and old_Qt is True:
            self.cluster_window.setFeatures(dockfeatures)
        self.addDockWidget(Qt.DockWidgetArea.TopDockWidgetArea, self.cluster_window)
        self.cluster_window.hide()
        self.cluster_window.message.connect(self.dockwidget_message)
        self.cluster_window.clusterwindow_closed.connect(self.launch_cluster_window)

        self.spotlist_window = SpotListWindow(
            self.actionSpot_List, self.spots, dark=theme.is_it_dark()
        )
        self.spotlist_window.setObjectName("spotlist-window")
        if os.environ.get("WAYLAND_DISPLAY") and old_Qt is True:
            self.spotlist_window.setFeatures(dockfeatures)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.spotlist_window)
        self.spotlist_window.hide()
        self.spotlist_window.message.connect(self.dockwidget_message)
        self.spotlist_window.spotlistwindow_closed.connect(self.launch_spotlist_window)

        self._configure_docking()

        self.log_entry.clearinputs()
        self.load_contest()
        self.macros.read()
        self.setup_language_menu()

        self.settings = QSettings("K6GTE", "not1mm")
        if self.settings.value("windowState") is not None:
            self.restoreState(self.settings.value("windowState"))
        if self.settings.value("geometry") is not None:
            self.restoreGeometry(self.settings.value("geometry"))
        if self.log_entry_window is not None:
            self.actionLog_Entry.setChecked(not self.log_entry_window.isHidden())

        self.actionLog_Window.setChecked(self.pref.get("logwindow", False))
        if self.actionLog_Window.isChecked():
            self.log_window.show()
        else:
            self.log_window.hide()

        self.actionBandmap.setChecked(self.pref.get("bandmapwindow", False))
        if self.actionBandmap.isChecked():
            self.bandmap_window.show()
            self.bandmap_window.setActive(True)
        else:
            self.bandmap_window.hide()
            self.bandmap_window.setActive(False)

        self.actionCluster.setChecked(self.pref.get("clusterwindow", False))
        if self.actionCluster.isChecked():
            self.cluster_window.show()
        else:
            self.cluster_window.hide()

        self.actionSpot_List.setChecked(self.pref.get("spotlistwindow", False))
        if self.actionSpot_List.isChecked():
            self.spotlist_window.show()
            self.spotlist_window.setActive(True)
        else:
            self.spotlist_window.hide()
            self.spotlist_window.setActive(False)

        self.actionGroup_Chat.setChecked(self.pref.get("chatwindow", False))
        if self.actionGroup_Chat.isChecked():
            self.chat_window.show()
            self.chat_window.setActive(True)
        else:
            self.chat_window.hide()
            self.chat_window.setActive(False)

        self.actionCheck_Window.setChecked(self.pref.get("checkwindow", False))
        if self.actionCheck_Window.isChecked():
            self.check_window.show()
            self.check_window.setActive(True)
        else:
            self.check_window.hide()
            self.check_window.setActive(False)

        self.actionRate_Window.setChecked(self.pref.get("ratewindow", False))
        if self.actionRate_Window.isChecked():
            self.rate_window.show()
            self.rate_window.setActive(True)
        else:
            self.rate_window.hide()
            self.rate_window.setActive(False)

        self.actionStatistics.setChecked(self.pref.get("statisticswindow", False))
        if self.actionStatistics.isChecked():
            self.statistics_window.show()
            self.statistics_window.setActive(True)
            self.statistics_window.get_run_and_total_qs()
        else:
            self.statistics_window.hide()
            self.statistics_window.setActive(False)

        self.actionDXCC.setChecked(self.pref.get("dxccwindow", False))
        if self.actionDXCC.isChecked():
            self.dxcc_window.show()
            self.dxcc_window.setActive(True)
            self.dxcc_window.get_log()
        else:
            self.dxcc_window.hide()
            self.dxcc_window.setActive(False)

        self.actionZone.setChecked(self.pref.get("zonewindow", False))
        if self.actionZone.isChecked():
            self.zone_window.show()
            self.zone_window.setActive(True)
            self.zone_window.get_log()
        else:
            self.zone_window.hide()
            self.zone_window.setActive(False)

        self.actionMultipliers.setChecked(self.pref.get("multiplierwindow", False))
        if self.actionMultipliers.isChecked():
            self.multiplier_window.show()
            self.multiplier_window.setActive(True)
            self.multiplier_window.get_log()
        else:
            self.multiplier_window.hide()
            self.multiplier_window.setActive(False)

        self.actionRotator.setChecked(self.pref.get("rotatorwindow", False))
        if self.actionRotator.isChecked():
            self.rotator_window.show()
            self.rotator_window.setActive(True)
        else:
            self.rotator_window.hide()
            self.rotator_window.setActive(False)

        self.actionVFO.setChecked(self.pref.get("vfowindow", False))
        if self.actionVFO.isChecked():
            self.vfo_window.show()
        else:
            self.vfo_window.hide()

        self.no_focus_dock_tabs()
        self.log_entry.cwspeed_spinbox_changed()

        if not DEBUG_ENABLED and VersionTest(__version__).test():
            self.show_message_box(
                "There is a newer version of not1mm available.\n"
                "You can update to the current version by using:\n\n"
                "pip install -U not1mm\n\tor\n"
                "pipx upgrade not1mm\n\tor\n"
                "uv tool install not1mm@latest",
                blocking=False,
            )

        self.udp_socket = QtNetwork.QUdpSocket()
        b_result = self.udp_socket.bind(
            QtNetwork.QHostAddress.SpecialAddress.AnyIPv4, 9876
        )
        logger.info(f"bind {b_result}")
        self.udp_socket.readyRead.connect(self.fldigi_on_udp_socket_ready_read)
        self.resolve_dirty_records()

    # Server stuff

    def resolve_dirty_records(self) -> None:
        """Go through dirty records and submit them to the server queue."""

        if (
            self.pref.get("useserver", False) is True
            and hasattr(self, "database")
            and datetime.datetime.now(tz=datetime.UTC) < self.server_seen
        ):
            records = self.database.fetch_all_dirty_contacts()
            print(f"Resolving {len(records)} unsent contacts.\n")
            if records:
                for contact in records:
                    contact["cmd"] = "POST"
                    stale = datetime.datetime.now(tz=datetime.UTC) + datetime.timedelta(
                        seconds=30
                    )
                    contact["expire"] = stale.isoformat()

                    self.server_commands.append(contact)

    def clear_dirty_flag(self, unique_id: str) -> None:
        """clear the dirty flag on record once response is returned from server."""
        self.database.clear_dirty_flag(unique_id)
        # show_dirty_records()

    def remove_confirmed_commands(self, data: dict) -> None:
        """Removed confirmed commands from the sent commands list."""
        for index, item in enumerate(self.server_commands):
            if item.get("ID") == data.get("unique_id") and item.get("cmd") == data.get(
                "subject"
            ):
                self.server_commands.pop(index)
                self.clear_dirty_flag(data.get("unique_id"))

    def check_for_stale_commands(self) -> None:
        """
        Check through server commands to see if there has not been a reply in 30 seconds.
        Resubmits those that are stale.
        """
        if self.pref.get("useserver", False) is True:
            for index, item in enumerate(self.server_commands):
                expired = datetime.datetime.strptime(
                    item.get("expire"), "%Y-%m-%dT%H:%M:%S.%f%z"
                ).astimezone(datetime.UTC)
                if datetime.datetime.now(tz=datetime.UTC) > expired:
                    newexpire = datetime.datetime.now(
                        tz=datetime.UTC
                    ) + datetime.timedelta(seconds=30)
                    self.server_commands[index]["expire"] = newexpire.isoformat()
                    try:
                        self.server_channel.send_as_json(self.server_commands[index])
                    except OSError as err:
                        logger.warning("%s", err)

    def server_message(self) -> None:
        msg = self.server_channel.getpacket()
        if msg:
            self.udp_fifo.put(msg)

    def update_utc_clock(self) -> None:
        """Show the UTC time. Start the timer again at the next full second."""
        now = datetime.datetime.now(tz=datetime.UTC)
        self.utc_clock.setText(now.strftime("%H:%M:%SZ"))
        self.utc_clock_timer.start(1000 - now.microsecond // 1000)

    def check_udp_queue(self) -> None:
        """checks the UDP datagram queue."""

        self.check_for_stale_commands()
        while not self.udp_fifo.empty():
            datagram = self.udp_fifo.get()
            try:
                json_data = loads(datagram.decode())
            except UnicodeDecodeError as err:
                the_error = f"Not Unicode: {err}\n{datagram}"
                logger.info(the_error)
                continue
            except JSONDecodeError as err:
                the_error = f"Not JSON: {err}\n{datagram}"
                logger.info(the_error)
                continue
            logger.info("%s", json_data)

            if json_data.get("cmd") == "PING":
                if json_data.get("host"):
                    self.server_seen = datetime.datetime.now(
                        tz=datetime.UTC
                    ) + datetime.timedelta(seconds=15)
                    # im_the_master
                    if self.pref.get("im_the_master", False) is True:
                        self.log_entry.set_server_icon_pixmap(self.blueserver)
                    else:
                        self.log_entry.set_server_icon_pixmap(self.greenserver)
                continue

            if json_data.get("cmd") == "CONTEST_REQUEST":
                if (
                    self.pref.get("useserver", False) is True
                    and self.pref.get("im_the_master", False) is True
                ):
                    cmd = self.contest_settings.copy()
                    cmd["cmd"] = "NEWDB"
                    stale = datetime.datetime.now(tz=datetime.UTC) + datetime.timedelta(
                        seconds=30
                    )
                    cmd["expire"] = stale.isoformat()
                    cmd["NetBiosName"] = socket.gethostname()
                    cmd["Operator"] = self.pref.get("current_op", "")
                    cmd["ID"] = uuid.uuid4().hex
                    cmd["Station"] = self.station
                    try:
                        self.server_channel.send_as_json(cmd)
                    except OSError as err:
                        logger.warning("%s", err)
                continue

            if json_data.get("cmd") == "RESPONSE":
                if json_data.get("recipient") == socket.gethostname():
                    if json_data.get("subject") == "GET_SN":
                        # {
                        #     "cmd": "RESPONSE",
                        #     "recipient": "NetBiosName",
                        #     "subject": "GET_SN",
                        #     "sn": int or None,
                        # }
                        self.log_entry.current_sn = json_data.get("sn")
                        continue

                    if json_data.get("subject") == "HOSTINFO":
                        # self.groupcall = json_data.get("groupcall", "")
                        # self.myclassEntry.setText(str(json_data.get("groupclass", "")))
                        # self.mysectionEntry.setText(
                        #     str(json_data.get("groupsection", ""))
                        # )
                        # self.group_call_indicator.setText(self.groupcall.center(14))
                        # self.changemyclass()
                        # self.changemysection()
                        # self.mycallEntry.hide()
                        # self.server_seen = datetime.now() + timedelta(seconds=30)
                        # self.group_call_indicator.setStyleSheet(
                        #     "border: 1px solid green;"
                        # )
                        return
                    if json_data.get("subject") == "LOG":
                        ...
                        # self.infoline.setText("Server Generated Log.")

                    if json_data.get("subject") == "ISDUPE":
                        # TODO
                        info = getattr(self.log_entry, "_contact_info", None)
                        if info is not None:
                            self.log_entry._contact_info = replace(
                                info,
                                is_dupe=bool(json_data.get("isdupe", False)),
                            )
                        self.log_entry._show_contact_status(
                            getattr(self.log_entry, "_contact_info", None)
                        )

                    if json_data.get("subject") == "POST":
                        self.remove_confirmed_commands(json_data)
                    if json_data.get("subject") == "DELETE":
                        self.remove_confirmed_commands(json_data)
                    if json_data.get("subject") == "CONTACTCHANGED":
                        self.remove_confirmed_commands(json_data)
                    if json_data.get("subject") == "NEWDB":
                        self.remove_confirmed_commands(json_data)

                continue

            if json_data.get("cmd") == "CHAT":
                # print(f"Got {json_data.get('cmd')} {json_data=}")
                # self.display_chat(json_data.get("sender"), json_data.get("message"))
                # {"cmd": "CHAT", "sender": "N2CQR", "message": "I worked your mama on 80 meters."}
                self.chat_window.msg_from_main(json_data)
                continue

            if json_data.get("cmd") == "GROUPQUERY":
                ...
                # print(f"Got {json_data.get('cmd')} {json_data=}")
                # if self.groupcall:
                #     self.send_status_udp()

    def fldigi_on_udp_socket_ready_read(self) -> None:
        """Gets called when there a UDP packet available."""
        datagram, _, _ = self.udp_socket.readDatagram(
            self.udp_socket.pendingDatagramSize()
        )
        print(f"{datagram=}")
        self.fldigi_qso(datagram.decode())

    def load_call_history(self) -> None:
        """Display filepicker and load chosen call history file."""
        filename = self.filepicker("other")
        if filename:
            self.database.create_callhistory_table()
            self.database.delete_callhistory()

            try:
                with open(
                    filename, "rt", encoding="utf-8", errors="ignore"
                ) as file_descriptor:
                    lines = file_descriptor.readlines()
                    substring_to_find = "!!Order!!"
                    found_index = -1  # Initialize to -1 to indicate not found

                    for index, item in enumerate(lines):
                        if substring_to_find in item and "#" not in item:
                            found_index = index
                            break  # Exit the loop once found

                    if found_index != -1:
                        item_names = lines[found_index].strip().split(",")
                        # ['!!Order!!', 'Call', 'Sect', 'State', 'CK', 'UserText', '']
                        item_names = item_names[1:]
                        # ['Call', 'Sect', 'State', 'CK', 'UserText', '']
                        lines = lines[found_index + 1 :]
                        group_list = []
                        for line in lines:
                            if line.startswith("#"):
                                continue
                            group = {}
                            fields = line.strip().split(",")
                            # ['4U1WB','MDC','DC','89','']
                            number_of_fields = len(fields)
                            count = 0
                            try:
                                for item in item_names:
                                    if item == "":
                                        continue
                                    if count < number_of_fields:
                                        group[item] = fields[count]
                                    else:
                                        group[item] = ""
                                    count += 1
                                group_list.append(group)
                            except IndexError:
                                ...
                        self.database.add_callhistory_items(group_list)
            except FileNotFoundError as err:
                self.show_message_box(f"{err}", blocking=False)

    def on_focus_changed(self, focused_widget: QtWidgets.QWidget):
        """Called when text entry focus has changed."""
        # There is no contest object at all until one is loaded; the flag is
        # read defensively for the same reason hasattr() was.
        if self.use_esm and getattr(self.contest, "UsesESM", False):
            self.contest.process_esm(self.log_entry, new_focused_widget=focused_widget)

    def dockwidget_message(self, msg: dict) -> None:
        """incomming signals from widgets"""
        if msg:
            # Pass delete message from log window to server.
            if (
                msg.get("cmd", "") == "DELETED"
                and self.pref.get("useserver", False) is True
            ):
                stale = datetime.datetime.now(tz=datetime.UTC) + datetime.timedelta(
                    seconds=30
                )
                msg["cmd"] = "DELETE"
                msg["expire"] = stale.isoformat()
                msg["station"] = socket.gethostname()
                msg["unique_id"] = msg.get("ID")
                self.server_commands.append(msg)
                try:
                    self.server_channel.send_as_json(msg)
                except OSError as err:
                    logger.warning("%s", err)

            if (
                msg.get("cmd", "") == "CONTACTCHANGED"
                and self.pref.get("useserver", False) is True
            ):
                stale = datetime.datetime.now(tz=datetime.UTC) + datetime.timedelta(
                    seconds=30
                )
                msg["expire"] = stale.isoformat()
                msg["station"] = socket.gethostname()
                msg["unique_id"] = msg.get("ID")
                self.server_commands.append(msg)
                try:
                    self.server_channel.send_as_json(msg)
                except OSError as err:
                    logger.warning("%s", err)

            # TODO
            if msg.get("cmd", "") in ["CONTACTCHANGED", "DELETE", "DELETED"]:
                self.recalculate_mults()
                self.spots.refresh()
                if self.statistics_window:
                    self.statistics_window.msg_from_main(msg)
                if self.dxcc_window:
                    self.dxcc_window.msg_from_main(msg)
                if self.zone_window:
                    self.zone_window.msg_from_main(msg)
                if self.multiplier_window:
                    self.multiplier_window.msg_from_main(msg)
                if self.rate_window:
                    self.rate_window.msg_from_main(msg)
                self.log_entry.check_callsign(self.log_entry.callsign.text())

            if msg.get("cmd", "") == "GETCOLUMNS":
                if hasattr(self.contest, "columns"):
                    cmd = {}
                    cmd["cmd"] = "SHOWCOLUMNS"
                    cmd["COLUMNS"] = self.contest.columns
                    if self.log_window:
                        self.log_window.msg_from_main(cmd)
                return
            if msg.get("cmd", "") == "TUNE":
                # b'{"cmd": "TUNE", "freq": 7.0235, "spot": "MM0DGI"}'
                self.log_entry.clearinputs()
                if self.vfo_window:
                    self.vfo_window.msg_from_main(msg)
                vfo = msg.get("freq")
                vfo = float(vfo) * 1000
                if self.rig_control:
                    self.rig_control.set_vfo(int(vfo))
                spot = msg.get("spot", "")
                if spot == "CQ":  # saved CQ frequency, switch to RUN
                    self.log_entry.clearinputs()
                    self.log_entry.set_running(True)
                    return
                self.log_entry.callsign.setText(spot)
                self.log_entry.callsign_changed()
                self.log_entry.callsign.setFocus()
                self.log_entry.callsign.activateWindow()
                self.log_entry.set_running(False)
                return

            if msg.get("cmd", "") == "SPOTNEAR":
                # Show the spot near the VFO as gray hint, a dupe with "~".
                self.spot_near = msg.get("call", "")
                hint = "~" + self.spot_near if msg.get("dupe") else self.spot_near
                self.log_entry.callsign.setPlaceholderText(hint)
                return

            if msg.get("cmd", "") == "CHANGECALL":
                self.activateWindow()
                self.log_entry.callsign.setText(msg.get("call", ""))
                self.log_entry.callsign.setFocus()
                self.log_entry.callsign_changed()

            if msg.get("cmd", "") == "CHECKSPOTS" and self.check_window:
                msg["call"] = self.log_entry.callsign.text()
                self.check_window.msg_from_main(msg)

            # '{"cmd": "LOOKUP_RESPONSE", "station": "fredo", "result": {"call": "K6GTE", "aliases": "KM6HQI", "dxcc": "291", "nickname": "Mike", "fname": "Michael C", "name": "Bridak", "addr1": "2854 W Bridgeport Ave", "addr2": "Anaheim", "state": "CA", "zip": "92804", "country": "United States", "lat": "33.825460", "lon": "-117.987510", "grid": "DM13at", "county": "Orange", "ccode": "271", "fips": "06059", "land": "United States", "efdate": "2021-01-13", "expdate": "2027-11-07", "class": "G", "codes": "HVIE", "email": "michael.bridak@gmail.com", "u_views": "3049", "bio": "7232", "biodate": "2023-04-10 17:56:55", "image": "https://cdn-xml.qrz.com/e/k6gte/qsl.png", "imageinfo": "285:545:99376", "moddate": "2021-04-08 21:41:07", "MSA": "5945", "AreaCode": "714", "TimeZone": "Pacific", "GMTOffset": "-8", "DST": "Y", "eqsl": "0", "mqsl": "1", "cqzone": "3", "ituzone": "6", "born": "1967", "lotw": "1", "user": "K6GTE", "geoloc": "geocode", "name_fmt": "Michael C \\"Mike\\" Bridak"}}'

            if (
                msg.get("cmd", "") == "LOOKUP_RESPONSE"
                and msg.get("result", None) is not None
            ):
                fname = msg.get("result", {}).get("fname", "")
                name = msg.get("result", {}).get("name", "")
                grid = msg.get("result", {}).get("grid", "")
                nickname = msg.get("result", {}).get("nickname", "")

                if self.contest and "General Logging" in self.contest.name:
                    box = self.log_entry.fields.by_column("Name")
                    if box is not None and nickname:
                        box.edit.setText(nickname)
                    elif box is not None and fname:
                        box.edit.setText(fname)
                    elif box is not None and name:
                        box.edit.setText(name)

                if isinstance(grid, str) and len(grid) > 0:
                    self.log_entry.contact["GridSquare"] = grid
                    if self.station.get("GridSquare", ""):
                        heading = bearing(self.station.get("GridSquare", ""), grid)
                        kilometers = distance(self.station.get("GridSquare", ""), grid)
                        self.log_entry.set_heading_distance(
                            f"{grid} Hdg {heading}° LP {reciprocal(heading)}° / "
                            f"distance {int(kilometers * 0.621371)}mi {kilometers}km"
                            f" {msg.get('result', {}).get('name_fmt', '')}"
                        )
                        self.log_entry.request_rotator_azimuth(float(heading))

            if (
                msg.get("cmd", "") == "CHAT"
                and self.pref.get("useserver", False) is True
            ):
                msg["sender"] = self.pref.get("current_op", "")
                try:
                    self.server_channel.send_as_json(msg)
                except OSError as err:
                    logger.warning("%s", err)
                return

            if msg.get("cmd", "") == "SPACEWEATHER":
                # cmd["cmd"] = "SPACEWEATHER"
                # cmd["date"] = match.group(1)
                # cmd["hour"] = match.group(2)
                # cmd["sfi"] = match.group(3)
                # cmd["aindex"] = match.group(4)
                # cmd["kindex"] = match.group(5)
                # cmd["conditions"] = match.group(6).strip()
                # cmd["source"] = match.group(7)
                self.spaceweather = f"SFI: {msg.get('sfi', '')} A: {msg.get('aindex', '')} K: {msg.get('kindex', '')}"
                self.set_window_title()

    def ft8_handler(self, packet: dict) -> None:
        """Pass a logged WSJT-X/FlDigi packet to the current entry."""
        entry = getattr(self, "log_entry", None)
        contest = getattr(self, "contest", None)
        if entry is not None and contest is not None:
            contest.ft8_handler(entry, packet)

    def fldigi_qso(self, result: str) -> None:
        """
        gets called when there is a new fldigi qso logged.

        {
            'FREQ': '7.029500',
            'CALL': 'DL2DSL',
            'MODE': 'RTTY',
            'NAME': 'BOB',
            'QSO_DATE': '20240904',
            'QSO_DATE_OFF': '20240904',
            'TIME_OFF': '212825',
            'TIME_ON': '212800',
            'RST_RCVD': '599',
            'RST_SENT': '599',
            'BAND': '40M',
            'COUNTRY': 'FED. REP. OF GERMANY',
            'CQZ': '14',
            'STX': '000',
            'STX_STRING': '1D ORG',
            'CLASS': '1D',
            'ARRL_SECT': 'DX',
            'TX_PWR': '0',
            'OPERATOR': 'K6GTE',
            'STATION_CALLSIGN': 'K6GTE',
            'MY_GRIDSQUARE': 'DM13AT',
            'MY_CITY': 'ANAHEIM, CA',
            'MY_STATE': 'CA'
        }

        """

        if result and result != "NONE":
            datadict = {}
            splitdata = result.upper().strip().split("<")
            try:
                for data in splitdata:
                    if data:
                        tag = data.split(":")
                        if tag == ["EOR>"]:
                            break
                        datadict[tag[0]] = tag[1].split(">")[1].strip()
            except IndexError:
                logger.debug(f"Parse error: {result=} {data=} {tag=}")
            logger.debug(f"{datadict=}")
            print(f"{datadict=}")
            if getattr(self.contest, "SupportsFT8", False):
                self.contest.set_self()
                self.ft8_handler(datadict)

    def set_radio_icon(self, state: int) -> None:
        """
        Change CAT icon state

        Parameters
        ----------
        state : int
        The state of the CAT icon. 0 = grey, 1 = red, 2 = green

        Returns
        -------
        None
        """

        displaystate = [self.radio_grey, self.radio_red, self.radio_green]
        try:
            self.log_entry.radio_icon.setPixmap(displaystate[state])
        except (IndexError, TypeError) as err:
            logger.debug(err)

    def _active_vfo(self):
        """The selected radio VFO, or None before discovery."""
        radio = self.__dict__.get("rig_control")
        if radio is None:
            return None
        return getattr(radio, "active_vfo", None)

    def _current_rotator_key(self) -> str:
        """Return the selected rotator key, falling back to the first one."""
        selected = getattr(self.rotator_window, "selected_key", None)
        return resolve_rotator_key(self.pref, selected)

    def _ensure_active_radio_key(self) -> str:
        """Return the configured active radio key, falling back to the first."""
        self.active_radio_key = resolve_radio_key(
            self.pref, getattr(self, "active_radio_key", None)
        )
        return self.active_radio_key

    def _active_radio_entry(self) -> dict:
        """Return the normalized configuration entry of the active radio."""
        key = self._ensure_active_radio_key()
        return radio_entry(self.pref, key)

    def _radio_cw_type(self) -> str:
        """Return the active radio's CW keying method."""
        return self._active_radio_entry().get("cw_type", "none")

    def _radio_sound_output(self) -> str:
        """Return the active radio's output sound device name."""
        return self._active_radio_entry().get("sound_output", "default")

    def _stop_radio(self) -> None:
        """Unbind and stop the current active radio controller."""
        self._unbind_active_vfo()
        radio = self.rig_control
        if radio is not None:
            for signal, slot in (
                (radio.active_vfo_changed, self._on_active_vfo_changed),
                (radio.vfos_changed, self._on_vfos_changed),
            ):
                try:
                    signal.disconnect(slot)
                except (TypeError, RuntimeError):
                    ...
            try:
                radio.stop()
            except (RuntimeError, AttributeError):
                ...
        self.rig_control = None
        self.vfo = []
        self._update_vfo_label(None)
        self._active_vfo_band = None

    def _start_radio(self, entry: dict) -> None:
        """Create and start the active radio controller and CAT worker."""
        self.rig_control = Radio(entry)
        self.vfo = self.rig_control.vfos
        self.rig_control.active_vfo_changed.connect(self._on_active_vfo_changed)
        self.rig_control.vfos_changed.connect(self._on_vfos_changed)
        timer = getattr(self, "radio_housekeeping_timer", None)
        if timer is not None:
            timer.setInterval(max(50, int(entry["poll_interval"])))
        self.rig_control.start()
        vfo_window = getattr(self, "vfo_window", None)
        if vfo_window is not None:
            vfo_window.set_radio(self.rig_control)

    def _configure_cw(self, entry: dict) -> None:
        """Create or replace the CW interface from a radio entry if changed."""
        cw_type = entry.get("cw_type", "none")
        cw_host = entry.get("cw_host", "localhost")
        cw_port = int(entry.get("cw_port", 6789))
        cw_serial_port = entry.get("cw_serial_port", "/dev/ttyUSB0")
        signature = (
            cw_type,
            cw_host,
            cw_port,
            cw_serial_port,
            entry.get("cw_key_mode", "Iambic B"),
            entry.get("cw_key_out", "Key Out 1"),
            bool(entry.get("cw_paddle_swap", False)),
            bool(entry.get("cw_auto_space", False)),
            bool(entry.get("cw_ct_spacing", False)),
        )
        if signature == self._cw_signature:
            return
        if self.cw is not None and hasattr(self.cw, "close"):
            self.cw.close()
        speed = int(self.pref.get("cw_speed", 20))
        if cw_type in ("cwdaemon", "winkeyer", "winkeyer_serial", "cat"):
            self.cw = CW(entry, speed)
            self.log_entry.set_cw_speed(speed)
        else:
            self.cw = None
        self._cw_signature = signature

    def _apply_sound_output(self, entry: dict) -> None:
        """Apply the active radio's output sound device to voice keying."""
        voice = getattr(self, "voice_process", None)
        if voice is not None:
            voice.sounddevice = entry.get("sound_output", "default")

    def _apply_active_radio(self, force: bool = False) -> None:
        """Start or reconfigure the active radio as needed."""
        key = self._ensure_active_radio_key()
        entry = self._active_radio_entry()
        signature = (
            key,
            entry["cat"],
            entry["host"],
            entry["port"],
            entry["poll_interval"],
        )
        if force or self.rig_control is None or signature != self._radio_signature:
            self._stop_radio()
            self._start_radio(entry)
            self._radio_signature = signature
        else:
            timer = getattr(self, "radio_housekeeping_timer", None)
            if timer is not None:
                timer.setInterval(max(50, int(entry["poll_interval"])))
        self._configure_cw(entry)
        self._apply_sound_output(entry)
        self._update_vfo_label(self._active_vfo())

    def select_active_radio(self, key: str) -> bool:
        """Switch the active radio to the configured radio with *key*."""
        radios = get_entries(self.pref, SECTION_RADIOS)
        if key not in radios:
            return False
        if key == getattr(self, "active_radio_key", None) and self.rig_control:
            return True
        self.active_radio_key = key
        self._apply_active_radio(force=True)
        return True

    def select_active_vfo(self, vfo_id: str) -> bool:
        """Select a discovered VFO on the active radio as the main input."""
        radio = self.rig_control
        if radio is None:
            return False
        if not any(vfo.id == vfo_id for vfo in radio.vfos):
            return False
        radio.select_vfo(vfo_id)
        return True

    def _build_log_entry_menu(self) -> QtWidgets.QMenu:
        """Build the log-entry context menu for radio and VFO selection."""
        parent = self if isinstance(self, QtWidgets.QWidget) else None
        menu = QtWidgets.QMenu(parent)
        radio_menu = menu.addMenu("Radio")
        radios = get_entries(self.pref, SECTION_RADIOS)
        active_key = self._ensure_active_radio_key()
        for key, entry in radios.items():
            name = str(entry.get("name", "") or key)
            action = radio_menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(key == active_key)
            action.triggered.connect(
                lambda _checked=False, radio_key=key: self.select_active_radio(
                    radio_key
                )
            )
        if not radios:
            action = radio_menu.addAction("No radios configured")
            action.setEnabled(False)

        vfo_menu = menu.addMenu("VFO")
        vfos = list(getattr(self.rig_control, "vfos", ()) or ())
        active_vfo = getattr(self.rig_control, "active_vfo", None)
        for vfo in vfos:
            action = vfo_menu.addAction(vfo.label)
            action.setCheckable(True)
            action.setChecked(vfo is active_vfo)
            action.triggered.connect(
                lambda _checked=False, vfo_id=vfo.id: self.select_active_vfo(vfo_id)
            )
        if not vfos:
            action = vfo_menu.addAction("No VFOs discovered")
            action.setEnabled(False)
        return menu

    def _show_log_entry_menu(self, global_pos) -> None:
        menu = self._build_log_entry_menu()
        menu.exec(global_pos)
        menu.deleteLater()

    def _log_entry_context_menu_requested(self, pos) -> None:
        widget = self.sender()
        if isinstance(widget, QtWidgets.QWidget):
            global_pos = widget.mapToGlobal(pos)
        else:
            global_pos = self.mapToGlobal(pos)
        self._show_log_entry_menu(global_pos)

    def _vfo_memory_key(self, vfo) -> str:
        """Return the band-memory key, scoped to the active radio."""
        return vfo_memory_key(
            self.pref,
            getattr(self, "active_radio_key", None),
            None if vfo is None else vfo.id,
        )

    def _active_band_memory_key(self) -> str:
        return self._vfo_memory_key(self._active_vfo())

    def get_band_memory(self, vfo_name: str) -> dict:
        """
        Return the stored frequencies of one VFO from the "band_memory"
        preference. The dict maps "<band>|<mode>" to a frequency in Hz.
        The first VFO keeps the legacy "vfoa" key; other VFOs use their own.
        """
        band_memory = self.pref.get("band_memory")
        if not isinstance(band_memory, dict):
            return {}
        memory = band_memory.get(vfo_name)
        return memory if isinstance(memory, dict) else {}

    def update_band_memory(
        self, vfo_name: str, vfo: str, band: str | None = None
    ) -> None:
        """
        Store the frequency of a VFO for its band and the current mode in
        the "band_memory" preference.

        The dict changes in memory on every new frequency. It is written to
        disk only when the band or mode changes, and on shutdown.
        """
        if not str(vfo).isnumeric() or self.current_mode not in ("CW", "SSB", "RTTY"):
            return
        if band is None:
            band = getband(str(vfo))
        if not band:
            return
        key = f"{band}|{self.current_mode}"
        memory = self.get_band_memory(vfo_name)
        if memory.get(key) == int(vfo):
            return
        # last_key = self.band_memory_key.get(vfo_name)
        # Build new dicts. Do not change the dict in Preferences._defaults.
        band_memory = self.pref.get("band_memory")
        band_memory = dict(band_memory) if isinstance(band_memory, dict) else {}
        band_memory[vfo_name] = {**memory, key: int(vfo)}
        self.pref["band_memory"] = band_memory
        self.band_memory_key[vfo_name] = key

    def _shutdown(self) -> None:
        """Common cleanup for quit_app and closeEvent."""

        Preferences.save()
        self.log_entry.shutdown()
        timer = getattr(self, "radio_housekeeping_timer", None)
        if timer is not None:
            timer.stop()

        if self.tray_icon is not None:
            self.tray_icon.hide()

        try:
            if self.cw is not None and hasattr(self.cw, "close"):
                self.cw.close()
        except (RuntimeError, AttributeError):
            pass

        try:
            if self.rig_control is not None:
                self.rig_control.stop()
        except (RuntimeError, AttributeError):
            ...

        try:
            if self.rtc_thread.isRunning():
                self.rtc_service.time_to_quit = True
                self.rtc_thread.quit()
                self.rtc_thread.wait(1000)
        except (RuntimeError, AttributeError):
            ...

        try:
            if self.voice_thread.isRunning():
                self.voice_process.stop_voice()
                self.voice_process.time_to_quit = True
                self.voice_thread.quit()
                self.voice_thread.wait(1000)
        except (RuntimeError, AttributeError):
            ...

        cmd: dict[str, str] = {"cmd": "HALT"}
        if self.bandmap_window:
            self.bandmap_window.msg_from_main(cmd)
        if self.log_window:
            self.log_window.msg_from_main(cmd)
        if self.lookup_service:
            self.lookup_service.msg_from_main(cmd)

    def quit_app(self) -> None:
        """
        Send multicast quit message, then quit the program.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """
        self.main_window_closing = True
        self._shutdown()
        app.quit()

    def show_message_box(self, message: str, blocking: bool = True) -> None:
        """
        Displays a dialog box with a message.

        Paramters
        ---------
        message : str

        Returns
        -------
        None
        """

        self.statusbar.showMessage(message, 300_000)

        if self.tray_icon is not None:
            self.tray_icon.showMessage(
                "Message from Not1MM",
                message,
                QSystemTrayIcon.MessageIcon.NoIcon,
                10000,
            )
        else:
            message_box = QtWidgets.QMessageBox()
            if self.current_palette:
                message_box.setPalette(self.current_palette)
            message_box.setIcon(QtWidgets.QMessageBox.Icon.Information)
            message_box.setText(message)
            message_box.setWindowTitle("Information")
            message_box.setStandardButtons(QtWidgets.QMessageBox.StandardButton.Ok)
            if blocking is False:
                message_box.setWindowModality(Qt.WindowModality.WindowModal)
            _ = message_box.exec()

    def show_about_dialog(self) -> None:
        """
        Show the About dialog when the menu item is clicked.

        Parameters
        ----------
        Takes no parameters.

        Returns
        -------
        None
        """

        self.about_dialog = About(fsutils.APP_DATA_PATH)
        if self.current_palette:
            self.about_dialog.setPalette(self.current_palette)

        self.about_dialog.donors.setSource(
            QtCore.QUrl.fromLocalFile(f"{fsutils.APP_DATA_PATH / 'donors.html'}")
        )
        self.about_dialog.open()

    def show_help_dialog(self):
        """
        Show the Help dialog when the menu item is clicked.

        Parameters
        ----------
        Takes no parameters.

        Returns
        -------
        None
        """

        self.about_dialog = About(fsutils.APP_DATA_PATH)
        if self.current_palette:
            self.about_dialog.setPalette(self.current_palette)

        self.about_dialog.setWindowTitle("Help")
        self.about_dialog.setGeometry(0, 0, 800, 600)
        self.about_dialog.donors.setSource(
            QtCore.QUrl.fromLocalFile(str(fsutils.APP_DATA_PATH / "not1mm.html"))
        )
        self.about_dialog.open()

    def update_masterscp(self) -> None:
        """
        Tries to update the MASTER.SCP file when the menu item is clicked.

        Displays a dialog advising if it was updated.

        Parameters
        ----------
        Takes no parameters.

        Returns
        -------
        None
        """

        if self.mscp.update_masterscp():
            self.show_message_box("MASTER.SCP file updated.", blocking=False)
            return
        self.show_message_box("MASTER.SCP could not be updated.", blocking=False)

    def edit_configuration_settings(self) -> None:
        """
        Configuration Settings was clicked

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        self.configuration_dialog = Settings(fsutils.APP_DATA_PATH, self.pref, self)
        if self.current_palette:
            self.configuration_dialog.setPalette(self.current_palette)
        self.configuration_dialog.usehamdb_radioButton.hide()
        self.configuration_dialog.accepted.connect(self.edit_configuration_return)
        self.configuration_dialog.exec()
        self.previous_language = self.pref.get("language", "en_US")

    def edit_configuration_return(self) -> None:
        """
        Returns here when configuration dialog closed with okay.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        # The dialog saved its configuration on accept.
        Preferences.save()
        # logger.debug("%s", f"{self.pref}")
        self.apply_preferences()
        self.voice_process.sounddevice = self._radio_sound_output()

        if self.pref.get("language", "en_US") != self.previous_language:
            install_language(app, self.pref.get("language", "en_US"))
            retranslate_all()
            self.macros.read()
            for key, action in self.language_actions.items():
                action.setChecked(key == self.pref.get("language", "en_US"))

    def new_database(self) -> None:
        """
        Create new database file.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        filename = self.filepicker("new")
        if filename:
            if filename[-3:] != ".db":
                filename += ".db"
            self.pref["current_database"] = os.path.basename(filename)
            Preferences.save()
            self.dbname = fsutils.USER_DATA_PATH / self.pref.get(
                "current_database", "ham.db"
            )
            self.database = DataBase(self.dbname, fsutils.APP_DATA_PATH)
            self.log_entry.contact = self.database.empty_contact.copy()
            self.log_entry.previous_contact = self.log_entry.contact
            self.station = self.database.fetch_station()
            if self.station is None:
                self.station = {}
            self.refresh_station_info()
            if self.rotator_window is not None:
                self.rotator_window.set_mygrid(self.station.get("GridSquare", ""))
            self.make_op_dir()
            cmd = {}
            cmd["cmd"] = "NEWDB"
            if self.log_window:
                self.log_window.msg_from_main(cmd)
            if self.rate_window:
                self.rate_window.msg_from_main(cmd)
            if self.statistics_window:
                self.statistics_window.msg_from_main(cmd)
            if self.dxcc_window:
                self.dxcc_window.msg_from_main(cmd)
            if self.zone_window:
                self.zone_window.msg_from_main(cmd)
            if self.multiplier_window:
                self.multiplier_window.msg_from_main(cmd)

            self.log_entry.clearinputs()
            self.edit_station_settings()

    def open_database(self) -> None:
        """
        Open existing database file.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        filename = self.filepicker("open")
        if filename:
            self.pref["current_database"] = os.path.basename(filename)
            Preferences.save()
            self.dbname = fsutils.USER_DATA_PATH / self.pref.get(
                "current_database", "ham.db"
            )
            self.database = DataBase(self.dbname, fsutils.MODULE_PATH)
            self.log_entry.contact = self.database.empty_contact.copy()
            self.log_entry.previous_contact = self.log_entry.contact
            self.station = self.database.fetch_station()
            if self.station is None:
                self.station = {}
            self.refresh_station_info()
            if self.rotator_window is not None:
                self.rotator_window.set_mygrid(self.station.get("GridSquare", ""))
            if self.station.get("Call", "") == "":
                self.edit_station_settings()
            self.make_op_dir()
            cmd = {}
            cmd["cmd"] = "NEWDB"
            if self.log_window:
                self.log_window.msg_from_main(cmd)
            if self.rate_window:
                self.rate_window.msg_from_main(cmd)
            if self.statistics_window:
                self.statistics_window.msg_from_main(cmd)
            if self.dxcc_window:
                self.dxcc_window.msg_from_main(cmd)
            if self.zone_window:
                self.zone_window.msg_from_main(cmd)
            if self.multiplier_window:
                self.multiplier_window.msg_from_main(cmd)

            self.log_entry.clearinputs()
            self.open_contest()

    def open_contest(self) -> None:
        """
        Switch to a different existing contest in existing database.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        logger.debug("Open Contest selected")
        contests = self.database.fetch_all_contests()
        logger.debug("%s", f"{contests}")

        if contests:
            self.contest_dialog = SelectContest(fsutils.APP_DATA_PATH)
            if self.current_palette:
                self.contest_dialog.setPalette(self.current_palette)

            self.contest_dialog.contest_list.setRowCount(0)
            self.contest_dialog.contest_list.setColumnCount(4)
            self.contest_dialog.contest_list.verticalHeader().setVisible(False)
            self.contest_dialog.contest_list.setColumnWidth(1, 200)
            self.contest_dialog.contest_list.setColumnWidth(2, 200)
            self.contest_dialog.contest_list.setHorizontalHeaderItem(
                0, QtWidgets.QTableWidgetItem("Contest Nr")
            )
            self.contest_dialog.contest_list.setHorizontalHeaderItem(
                1, QtWidgets.QTableWidgetItem("Contest Name")
            )
            self.contest_dialog.contest_list.setHorizontalHeaderItem(
                2, QtWidgets.QTableWidgetItem("Contest Start")
            )
            self.contest_dialog.contest_list.setHorizontalHeaderItem(
                3, QtWidgets.QTableWidgetItem("Not UIsed")
            )
            self.contest_dialog.contest_list.setColumnHidden(0, True)
            self.contest_dialog.contest_list.setColumnHidden(3, True)
            self.contest_dialog.accepted.connect(self.open_contest_return)
            for contest in contests:
                number_of_rows = self.contest_dialog.contest_list.rowCount()
                self.contest_dialog.contest_list.insertRow(number_of_rows)
                contest_nr = str(contest.get("ContestID", 1))
                # Show the contest the way the New Contest picker does --
                # "OK1WC Memorial Contest (MWC)", not the stored "ok1wc".  An
                # unknown or missing name is shown as it is; opening it may
                # still fail, but this list must not.
                contest_name = contest_label_for_basename(
                    contest.get("ContestName") or ""
                )
                start_date = contest.get("StartDate", 1)
                self.contest_dialog.contest_list.setItem(
                    number_of_rows, 0, QtWidgets.QTableWidgetItem(contest_nr)
                )
                self.contest_dialog.contest_list.setItem(
                    number_of_rows, 1, QtWidgets.QTableWidgetItem(contest_name)
                )
                self.contest_dialog.contest_list.setItem(
                    number_of_rows, 2, QtWidgets.QTableWidgetItem(start_date)
                )
        self.contest_dialog.show()

    def open_contest_return(self) -> None:
        """
        Called by open_contest when contest selected.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        selected_row = self.contest_dialog.contest_list.currentRow()
        contest = self.contest_dialog.contest_list.item(selected_row, 0).text()
        self.pref["contest"] = contest
        Preferences.save()
        logger.debug("Selected contest: %s", f"{contest}")
        self.load_contest()

    def refill_dropdown(self, target, source, fallback=None) -> None:
        """
        Refill Qcombobox widget with value.

        Parameters
        ----------
        target : QComboBox
        The target widget to be refilled
        source : str
        The value to be used to fill the target widget
        fallback : str, optional
        Value to pick when *source* is not present; the first entry is used
        when the fallback is absent too.

        Returns
        -------
        None
        """

        index = target.findText(source) if source is not None else -1
        if index < 0 and fallback is not None:
            index = target.findText(fallback)
            if index < 0 and target.count():
                index = 0
        target.setCurrentIndex(index)

    def edit_contest(self) -> None:
        """
        Edit the current contest settings.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        logger.debug("Edit contest Dialog")
        if self.contest is None:
            self.show_message_box("You have no contest defined.")
            return
        if self.contest_settings is None:
            return

        self.contest_dialog = NewContest(fsutils.APP_DATA_PATH, self)
        if self.current_palette:
            self.contest_dialog.setPalette(self.current_palette)
            self.contest_dialog.exchange.setPalette(self.current_palette)
            self.contest_dialog.operators.setPalette(self.current_palette)
            self.contest_dialog.contest.setPalette(self.current_palette)

        self.contest_dialog.setWindowTitle("Edit Contest")
        self.contest_dialog.title.setText("")
        self.contest_dialog.accepted.connect(self.save_edited_contest)
        # Select the entry that stands for the loaded contest.
        self.select_picker_entry(self.contest.BaseName)
        value = self.contest_settings.get("OperatorCategory")
        self.refill_dropdown(self.contest_dialog.operator_class, value)
        value = self.contest_settings.get("BandCategory")
        self.refill_dropdown(self.contest_dialog.band, value, fallback="ALL")
        if self.contest_dialog.band.count() == 2:
            self.contest_dialog.band.setCurrentIndex(1)
        value = self.contest_settings.get("PowerCategory")
        self.refill_dropdown(self.contest_dialog.power, value)
        value = self.contest_settings.get("ModeCategory")
        self.refill_dropdown(self.contest_dialog.mode, value, fallback="MIXED")
        value = self.contest_settings.get("OverlayCategory")
        self.refill_dropdown(self.contest_dialog.overlay, value)
        self.contest_dialog.operators.setText(self.contest_settings.get("Operators"))
        self.contest_dialog.soapbox.setPlainText(self.contest_settings.get("Soapbox"))
        self.contest_dialog.exchange.setText(self.contest_settings.get("SentExchange"))
        value = self.contest_settings.get("StationCategory")
        self.refill_dropdown(self.contest_dialog.station, value)
        value = self.contest_settings.get("AssistedCategory")
        self.refill_dropdown(self.contest_dialog.assisted, value)
        value = self.contest_settings.get("TransmitterCategory")
        self.refill_dropdown(self.contest_dialog.transmitter, value)
        value = self.contest_settings.get("StartDate")
        the_date, the_time = value.split()
        self.contest_dialog.dateTimeEdit.setDate(
            QtCore.QDate.fromString(the_date, "yyyy-MM-dd")
        )
        self.contest_dialog.dateTimeEdit.setCalendarPopup(True)
        self.contest_dialog.dateTimeEdit.setTime(
            QtCore.QTime.fromString(the_time, "hh:mm:ss")
        )
        self.contest_dialog.raise_()
        self.contest_dialog.activateWindow()
        self.contest_dialog.exec()

    def contest_basename_from_dialog(self) -> str:
        """The basename of the contest picked in the dialog.

        The picker's labels are derived from the plugins, so the basename they
        stand for travels as each entry's item data; the fold over the label
        remains only for an entry that somehow carries none.
        """
        picker = self.contest_dialog.contest
        chosen = picker.currentData()
        if chosen:
            return chosen
        label = picker.currentText()
        basename = contest_basename_for_display(label)
        if basename is None:
            # Not a contest we know about.  Store something that can be looked
            # up again rather than nothing, but say so.
            logger.warning("Unknown contest selected: %r", label)
            return label.lower().replace(" ", "_")
        return basename

    def select_picker_entry(self, basename: str) -> None:
        """Select the contest picker entry that stands for *basename*.

        The entry carries the basename as item data, so this is a lookup
        rather than a guess from its label.  A basename no longer installed
        leaves the picker on its current entry.
        """
        picker = self.contest_dialog.contest
        if not basename:
            return
        index = picker.findData(basename)
        if index < 0:
            # A value stored by an older version may be a picker label.
            legacy = contest_basename_for_display(basename)
            if legacy:
                index = picker.findData(legacy)
        if index >= 0:
            picker.setCurrentIndex(index)

    def save_edited_contest(self) -> None:
        """
        Save the edited contest.
        Called by edit_contest().

        Parameters
        ----------
        None

        Returns
        -------
        None
        """
        contest = {}
        contest["ContestName"] = self.contest_basename_from_dialog()
        contest["StartDate"] = self.contest_dialog.dateTimeEdit.dateTime().toString(
            "yyyy-MM-dd hh:mm:ss"
        )
        contest["OperatorCategory"] = self.contest_dialog.operator_class.currentText()
        contest["BandCategory"] = self.contest_dialog.band.currentText()
        contest["PowerCategory"] = self.contest_dialog.power.currentText()
        contest["ModeCategory"] = self.contest_dialog.mode.currentText()
        contest["OverlayCategory"] = self.contest_dialog.overlay.currentText()
        contest["Operators"] = self.contest_dialog.operators.text()
        contest["Soapbox"] = self.contest_dialog.soapbox.toPlainText()
        contest["SentExchange"] = self.contest_dialog.exchange.text()
        contest["ContestNR"] = self.pref.get("contest", 1)
        contest["StationCategory"] = self.contest_dialog.station.currentText()
        contest["AssistedCategory"] = self.contest_dialog.assisted.currentText()
        contest["TransmitterCategory"] = self.contest_dialog.transmitter.currentText()

        logger.debug("%s", f"{contest}")
        self.database.update_contest(contest)
        Preferences.save()
        self.load_contest()

    def warn_about_udc_limits(self) -> None:
        """Say once which UDC parameters not1mm does not implement yet.

        A UDC file can declare things not1mm only parses (a points rule list, a
        section list, a hand-coded Cabrillo line).  Loading it silently would
        score the contest wrongly, so the operator is told, once per contest
        for this session; the log keeps the full list either way.
        """
        unimplemented = getattr(self.contest, "UdcUnimplemented", ())
        if not unimplemented:
            return
        warned = getattr(self, "_udc_warned", None)
        if warned is None:
            warned = self._udc_warned = set()
        basename = self.contest.BaseName or self.contest.name
        if basename in warned:
            return
        warned.add(basename)
        logger.warning(
            "UDC %s: parsed but not applied: %s",
            basename,
            ", ".join(unimplemented),
        )
        self.show_message_box(
            f"{self.contest.DisplayName} comes from a UDC file.\n\n"
            "These parameters are not implemented by not1mm yet:\n\n"
            + "\n".join(f"  {item}" for item in unimplemented)
        )

    def load_contest(self) -> None:
        """
        Loads the contest stored in the preference file.
        If no contest is defined, a new contest is created.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        if self.pref.get("contest"):
            self.contest_settings = self.database.fetch_contest_by_id(
                self.pref.get("contest")
            )
            if self.contest_settings:
                try:
                    self.database.current_contest = self.pref.get("contest")
                    if self.contest_settings.get("ContestName"):
                        """Reset these in case a contest disabled them"""
                        self.log_entry.fields.apply_upper()
                        """Reset this too, in case user set it"""
                        self.RoverLocation = ""
                        """Inform check window in case this is a change of contest"""
                        if hasattr(self.check_window, "database"):
                            self.check_window.database.current_contest = self.pref.get(
                                "contest"
                            )

                        stored_name = self.contest_settings.get("ContestName")
                        try:
                            self.contest = load_contest(stored_name, self)
                        except ModuleNotFoundError:
                            # The stored id is no longer installed.  Open the
                            # log in General Logging so the contacts stay
                            # reachable; the operator picks the contest again
                            # afterwards.
                            logger.warning(
                                "Unknown contest %r: opening it as General Logging",
                                stored_name,
                            )
                            fallback = contest_metadata(FALLBACK_BASENAME)
                            if fallback is None:
                                self.pref["contest"] = 1
                                self.show_message_box("Contest not found")
                                return
                            self.contest = fallback(self)
                            self.show_message_box(
                                f"Unknown contest {stored_name!r}, opened as "
                                "General Logging. Select a valid contest "
                                "after loading."
                            )
                        logger.debug("Loaded Contest Name = %s", self.contest.name)
                        self.set_window_title()
                        self.contest.init_contest(self.log_entry)
                        self.warn_about_udc_limits()
                        self.log_entry.configure_band_modes(
                            self.contest, self.contest_settings, self.pref
                        )
                        logger.debug("%s", f"{self.contest_settings}")
                        if self.contest_settings.get("ModeCategory", "") == "CW":
                            self.setmode("CW")
                            self.radio_state["mode"] = "CW"
                            if self.rig_control and self.rig_control.online:
                                self.rig_control.set_mode("CW")
                            band = getband(str(self.radio_state.get("vfoa", "0.0")))
                            self.log_entry.set_band_indicator(band)
                            self.set_window_title()
                        if self.contest_settings.get("ModeCategory", "") == "RTTY":
                            self.setmode("RTTY")
                            self.radio_state["mode"] = "RTTY"
                            if self.rig_control and self.rig_control.online:
                                self.rig_control.set_mode("RTTY")
                            band = getband(str(self.radio_state.get("vfoa", "0.0")))
                            self.log_entry.set_band_indicator(band)
                            self.set_window_title()
                        if self.contest_settings.get("ModeCategory", "") in (
                            "SSB",
                            "PHONE",
                        ):
                            self.setmode("SSB")
                            if int(self.radio_state.get("vfoa", 0)) > 10000000:
                                self.radio_state["mode"] = "USB"
                            else:
                                self.radio_state["mode"] = "LSB"
                            band = getband(str(self.radio_state.get("vfoa", "0.0")))
                            self.log_entry.set_band_indicator(band)
                            self.set_window_title()
                            if self.rig_control:
                                self.rig_control.set_mode(self.radio_state.get("mode"))
                        self.update_rtc_xml()
                        spots = getattr(self, "spots", None)
                        if spots is not None:
                            spots.refresh()
                except ModuleNotFoundError:
                    self.pref["contest"] = 1
                    self.show_message_box("Contest not found")
                    # Nothing was loaded, so there is no contest to wire up.
                    # Without this the method goes on to use self.contest --
                    # None at startup -- and the window fails to open.
                    return

                if hasattr(self.contest, "mode"):
                    logger.debug("%s", f"  ****  {self.contest}")
                    self.log_entry.set_cw_speed_visible(
                        self.contest.mode in ["CW", "BOTH"]
                    )

                if self.contest.SupportsFT8:
                    self.contest.set_self()
                    self.ft8.set_callback(self.ft8_handler)
                else:
                    self.ft8.set_callback(None)

                self.log_entry.clearinputs()
                cmd = {}
                cmd["cmd"] = "NEWDB"
                if self.log_window:
                    self.log_window.msg_from_main(cmd)
                if self.rate_window:
                    self.rate_window.msg_from_main(cmd)
                if self.statistics_window:
                    self.statistics_window.msg_from_main(cmd)
                if self.dxcc_window:
                    self.dxcc_window.msg_from_main(cmd)
                if self.zone_window:
                    self.zone_window.msg_from_main(cmd)
                if self.multiplier_window:
                    self.multiplier_window.msg_from_main(cmd)
                # server
                if (
                    self.pref.get("useserver", False) is True
                    and self.pref.get("im_the_master", False) is True
                ):
                    cmd = self.contest_settings.copy()
                    cmd["cmd"] = "NEWDB"
                    stale = datetime.datetime.now(tz=datetime.UTC) + datetime.timedelta(
                        seconds=30
                    )
                    cmd["expire"] = stale.isoformat()
                    cmd["NetBiosName"] = socket.gethostname()
                    cmd["Operator"] = self.pref.get("current_op", "")
                    cmd["ID"] = uuid.uuid4().hex
                    cmd["Station"] = self.station
                    # self.server_commands.append(cmd)
                    # bytesToSend = bytes(dumps(self.log_entry.contact), encoding="ascii")
                    try:
                        self.server_channel.send_as_json(cmd)
                        # server_udp.sendto(bytesToSend, (multicast_group, int(multicast_port)))
                    except OSError as err:
                        logger.warning("%s", err)

                if hasattr(self.contest, "columns"):
                    cmd = {}
                    cmd["cmd"] = "SHOWCOLUMNS"
                    cmd["COLUMNS"] = self.contest.columns
                    if self.log_window:
                        self.log_window.msg_from_main(cmd)

                self.statusbar.showMessage(
                    f"{self.contest.name} loaded. Good DX!", 300_000
                )
            self.macros.read()

    def check_for_new_cty(self) -> None:
        """
        Checks for a new cty.dat file.
        The following steps are performed:
        - Check if the file exists
        - Check if the file is newer than the one in the data folder
        - If the file is newer, load it and show a message box

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        try:
            cty = notctyparser.BigCty(fsutils.APP_DATA_PATH / "cty.json")
            update_available = cty.check_update()
        except (AttributeError, ValueError, locale.Error) as the_error:
            logger.debug("cty parser returned an error: %s", the_error)
            return
        logger.debug("Newer cty file available %s", str(update_available))

        if update_available:
            try:
                updated = cty.update()
            except ResourceWarning as the_error:
                logger.debug("cty parser returned an error: %s", the_error)
                return
            if updated:
                cty.dump(fsutils.APP_DATA_PATH / "cty.json")
                self.show_message_box("cty file updated.", blocking=False)
                try:
                    with open(
                        fsutils.APP_DATA_PATH / "cty.json", "rt", encoding="utf-8"
                    ) as ctyfile:
                        self.ctyfile = loads(ctyfile.read())
                except (OSError, JSONDecodeError, TypeError) as err:
                    logger.critical(
                        f"There was an error {err} parsing the BigCity file."
                    )
                    self.show_message_box(
                        f"There was an error {err} parsing the BigCity file.",
                        blocking=False,
                    )

            else:
                self.show_message_box(
                    "An Error occurred updating file.", blocking=False
                )
        else:
            self.show_message_box("CTY file is up to date.", blocking=False)

    def filepicker(self, action: str) -> str:
        """
        Get a filename

        Parameters:
        ----------
        action: 'new' or 'open'

        Returns:
        -------
        str: filename
        """

        options = (
            QFileDialog.Option.DontUseNativeDialog
            | QFileDialog.Option.DontConfirmOverwrite
        )
        if action == "new":
            file, _ = QFileDialog.getSaveFileName(
                self,
                "Choose a Database",
                str(fsutils.USER_DATA_PATH),
                "Database (*.db)",
                options=options,
            )
        if action == "open":
            file, _ = QFileDialog.getOpenFileName(
                self,
                "Choose a Database",
                str(fsutils.USER_DATA_PATH),
                "Database (*.db)",
                options=options,
            )
        if action == "other":
            file, _ = QFileDialog.getOpenFileName(
                self,
                "Choose a File",
                "~/",
                "Any (*.*)",
                options=options,
            )
        return file

    def recalculate_mults(self) -> None:
        """Recalculate Multipliers"""
        self.contest.recalculate_mults()
        self.log_entry.clearinputs()

    def mark_all_dirty(self) -> None:
        """Mark all contacts dirty"""
        self.database.make_all_dirty()
        self.resolve_dirty_records()

    def synchronize_vfos_triggered(self) -> None:
        """When ticked, set both VFO A and B on supported rigs when set_vfo is called."""
        self.pref["synchronize_vfos"] = self.actionSynchronize_VFOs.isChecked()
        Preferences.save()
        if self.rig_control is not None:
            self.rig_control.set_sync_vfos(self.pref["synchronize_vfos"])

    def launch_log_entry_window(self) -> None:
        """Show or hide the Log Entry dock."""
        self.log_entry_window.setVisible(self.actionLog_Entry.isChecked())

    def _log_entry_visibility_changed(self, visible: bool) -> None:
        action = getattr(self, "actionLog_Entry", None)
        if action is not None:
            action.setChecked(visible)

    def launch_log_window(self) -> None:
        """Launch or close the log window"""
        self.pref["logwindow"] = self.actionLog_Window.isChecked()
        Preferences.save()
        if self.actionLog_Window.isChecked():
            self.log_window.show()
        else:
            self.log_window.hide()

    def launch_bandmap_window(self) -> None:
        """Launch or close the bandmap window"""
        self.pref["bandmapwindow"] = self.actionBandmap.isChecked()
        Preferences.save()
        if self.actionBandmap.isChecked():
            self.bandmap_window.show()
            self.bandmap_window.setActive(True)
        else:
            self.bandmap_window.hide()
            self.bandmap_window.setActive(False)

    def launch_cluster_window(self) -> None:
        """Launch or close the cluster window"""
        self.pref["clusterwindow"] = self.actionCluster.isChecked()
        Preferences.save()
        if self.actionCluster.isChecked():
            self.cluster_window.show()
        else:
            self.cluster_window.hide()

    def launch_spotlist_window(self) -> None:
        """Launch or close the spot list window"""
        self.pref["spotlistwindow"] = self.actionSpot_List.isChecked()
        Preferences.save()
        if self.actionSpot_List.isChecked():
            self.spotlist_window.show()
            self.spotlist_window.setActive(True)
        else:
            self.spotlist_window.hide()
            self.spotlist_window.setActive(False)

    def launch_check_window(self) -> None:
        """Launch or close the check window"""
        self.pref["checkwindow"] = self.actionCheck_Window.isChecked()
        Preferences.save()
        if self.actionCheck_Window.isChecked():
            self.check_window.show()
            self.check_window.setActive(True)
        else:
            self.check_window.hide()
            self.check_window.setActive(False)

    def launch_rate_window(self) -> None:
        """Launch or close the rate window"""
        self.pref["ratewindow"] = self.actionRate_Window.isChecked()
        Preferences.save()
        if self.actionRate_Window.isChecked():
            self.rate_window.show()
            self.rate_window.setActive(True)
        else:
            self.rate_window.hide()
            self.rate_window.setActive(False)

    def launch_stats_window(self) -> None:
        """Launch or close the stats window"""
        self.pref["statisticswindow"] = self.actionStatistics.isChecked()
        Preferences.save()
        if self.actionStatistics.isChecked():
            self.statistics_window.show()
            self.statistics_window.setActive(True)
            self.statistics_window.get_run_and_total_qs()
        else:
            self.statistics_window.hide()
            self.statistics_window.setActive(False)

    def launch_dxcc_window(self) -> None:
        """Launch or close the dxcc window"""
        self.pref["dxccwindow"] = self.actionDXCC.isChecked()
        Preferences.save()
        if self.actionDXCC.isChecked():
            self.dxcc_window.show()
            self.dxcc_window.setActive(True)
            self.dxcc_window.get_log()
        else:
            self.dxcc_window.hide()
            self.dxcc_window.setActive(False)

    def launch_zone_window(self) -> None:
        """Launch or close the zone window"""
        self.pref["zonewindow"] = self.actionZone.isChecked()
        Preferences.save()
        if self.actionZone.isChecked():
            self.zone_window.show()
            self.zone_window.setActive(True)
            self.zone_window.get_log()
        else:
            self.zone_window.hide()
            self.zone_window.setActive(False)

    def launch_rotator_window(self) -> None:
        """Launch or close the rotator window"""
        self.pref["rotatorwindow"] = self.actionRotator.isChecked()
        Preferences.save()
        if self.actionRotator.isChecked():
            self.rotator_window.show()
            self.rotator_window.setActive(True)
        else:
            self.rotator_window.hide()
            self.rotator_window.setActive(False)

    def launch_vfo(self) -> None:
        """Launch or close the VFO window"""
        self.pref["vfowindow"] = self.actionVFO.isChecked()
        Preferences.save()
        if self.actionVFO.isChecked():
            self.vfo_window.show()
        else:
            self.vfo_window.hide()

    def launch_chat_window(self) -> None:
        """Launch or close the chat window"""
        self.pref["chatwindow"] = self.actionGroup_Chat.isChecked()
        Preferences.save()
        if self.actionGroup_Chat.isChecked():
            self.chat_window.show()
            self.chat_window.setActive(True)
        else:
            self.chat_window.hide()
            self.chat_window.setActive(False)

    def mark_multiplier_windows_dirty(self) -> None:
        """Let the multiplier windows pick up a band change on their timer."""
        for name in ("dxcc_window", "zone_window", "multiplier_window"):
            window = getattr(self, name, None)
            if window is not None:
                window.mark_dirty()

    def changeEvent(self, event) -> None:
        if event.type() == QEvent.Type.WindowActivate:
            self.dark_watcher(QApplication.instance().styleHints().colorScheme())
        super().changeEvent(event)

    def dark_watcher(self, color_scheme: Qt.ColorScheme):
        """React to a desktop light/dark color scheme change."""
        theme.setDarkMode(self, setdarkmode=color_scheme == Qt.ColorScheme.Dark)

    def closeEvent(self, _event: QCloseEvent) -> None:
        """
        Write window size and position to config file.

        Parameters:
        ----------
        _event: QCloseEvent

        Returns:
        -------
        None
        """

        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("windowState", self.saveState())
        self.settings.sync()

        self._shutdown()
        _event.accept()

    def refresh_station_info(self) -> None:
        """Combine the station row with its cty.dat entry, once.

        The station editor fills the entity and both zones as the operator
        types their own call, so the saved row lacks only the primary prefix
        and the continent.  The scoring rules read this instead of asking the
        country file about the operator for every contact.

        A contest may cache what it derives from the station row (WAG's
        ``is_german``, the continent a points rule asks about), and the
        bandmap's spots were scored against the old station, so the contest
        and the spots are set up again whenever the station changes.
        """
        self.station_info = contact_info.station_facts(self.cty_lookup, self.station)
        if self.contest is not None:
            self.contest.init_contest(self.log_entry)
            spots = getattr(self, "spots", None)
            if spots is not None:
                spots.refresh()

    def cty_lookup(self, callsign: str) -> dict:
        """Lookup callsign in cty.dat file.

        Parameters
        ----------
        callsign : str
        callsign to lookup

        Returns
        -------
        return : dict
        {'entity': 'European Russia', 'cq': 16, 'itu': 29, 'continent': 'EU', 'lat': 53.65, 'long': -41.37, 'tz': 4.0, 'len': 2, 'primary_pfx': 'UA', 'exact_match': False}
        """
        callsign = callsign.upper()
        for count in reversed(range(len(callsign))):
            searchitem = callsign[: count + 1]
            result = {
                key: val for key, val in self.ctyfile.items() if key == searchitem
            }
            if not result:
                continue
            if result.get(searchitem).get("exact_match"):
                if searchitem == callsign:
                    return result
                continue
            return result

    def stop_cw(self) -> None:
        """Stops CW output"""
        self.log_entry.stop_auto_cq()
        if self.cw is not None:
            if self.cw.servertype == 1:
                self.cw.sendcw("\x1b4")
                return
            if self.cw.servertype in (2, 4):
                self.cw.winkeyer_stop()
                return
        if (
            self.rig_control
            and self.rig_control.online
            and self._radio_cw_type() == "cat"
        ):
            self.rig_control.stopcw()

    def stop_all(self) -> None:
        """Stop CW and rotator."""
        self.stop_cw()
        if self.rotator_window is not None:
            self.rotator_window.stop()
        # call self.stop_voice()
        self.voice_process.stop_voice()

    def mark_cq(self) -> None:
        """
        Mark CQ frequency in bandmap. Remember the last frequency so we don't re-add a new spot every few seconds.
        """
        freq = self.radio_state.get("vfoa")
        if not freq or int(freq) == self.cq_freq:
            return
        self.cq_freq = int(freq)
        self.spots.mark(
            "CQ",
            float(self.cq_freq / 1000),
            f"CQ {self.current_mode}",
            marked=True,
            replace=True,
        )

    def mark_spot(self, comment="", marked=False) -> None:
        """Mark the current call in the spots store."""
        freq = self.radio_state.get("vfoa")
        dx = self.log_entry.callsign.text()
        if freq and dx:
            self.spots.mark(dx, float(int(freq) / 1000), comment, marked=marked)

    def spot_dx(self) -> None:
        """Build a SPOTDX command and send it to the cluster window."""
        if self.cluster_window:
            freq = self.radio_state.get("vfoa")
            dx = self.log_entry.callsign.text()
            if freq and dx:
                cmd = {"cmd": "SPOTDX", "callsign": dx, "freq": float(int(freq) / 1000)}
            elif (
                self.log_entry.previous_contact["Call"]
                and self.log_entry.previous_contact["Freq"]
            ):
                cmd = {
                    "cmd": "SPOTDX",
                    "callsign": self.log_entry.previous_contact["Call"],
                    "freq": self.log_entry.previous_contact["Freq"],
                }
            else:
                cmd = None
            if cmd:
                self.cluster_window.msg_from_main(cmd)

    def process_key_bindings(self, event: QKeyEvent, obj=None) -> bool:
        """
        Common key intercept code for eventFilter and keyPressEvent.
        """
        if event.key() == Qt.Key.Key_Space:
            return self.log_entry.space_in_entry(obj)

        key_bindings = self.pref.get(
            "key_bindings", not1mm.actions.default_key_bindings
        )
        key_name = QKeySequence(event.key() | event.modifiers().value).toString()

        action = None
        entry = self.log_entry
        for context in binding_contexts(
            entry.fields, entry.callsign, entry.cw_entry, obj
        ):
            action = key_bindings.get(f"{context}:{key_name}", None)
            if action:
                break
        # generic binding
        if action is None:
            action = key_bindings.get(key_name, None)

        if action:
            if action_function := getattr(not1mm.actions, action, None):
                action_function(self, entry)
                return True
        return False  # key not handled here

    # SPACE walks to the next field the same way TAB does, except in a box the
    # contest lists in SpaceKeepsFocus or whose FieldSpec says a space is data
    # (a name, a grid, "Name 1010# SPC").  In the callsign it ends the call and
    # runs what was typed -- a command or a frequency.

    def eventFilter(self, obj, event) -> bool:
        """
        This intercepts key events on the input widgets.
        True: event processing stops here.
        False: further processing in the input widget (bindings like Ctrl+A),
        then forwarded to MainWindow.keyPressEvent.
        """

        if event.type() == QEvent.Type.FocusIn:
            self.log_entry.entry_focus_in(obj, event)
            return False
        if event.type() == QEvent.Type.FocusOut:
            self.log_entry.entry_focus_out(obj)
            return False
        if event.type() != QEvent.Type.KeyPress:
            return False
        return self.process_key_bindings(event, obj=obj)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # pylint: disable=invalid-name
        """
        This overrides Qt key event to catch keys not yet handled in the input widgets.
        """

        if self.process_key_bindings(event):
            return

        if event.key() == Qt.Key.Key_F1:
            if event.modifiers() == Qt.KeyboardModifier.ShiftModifier:
                self.log_entry.set_running(True)
                self.log_entry.start_auto_cq()
            self.log_entry.press_function_key("F1")
            return
        if event.key() == Qt.Key.Key_F2:
            self.log_entry.press_function_key("F2")
            return
        if event.key() == Qt.Key.Key_F3:
            self.log_entry.press_function_key("F3")
            return
        if event.key() == Qt.Key.Key_F4:
            self.log_entry.press_function_key("F4")
            return
        if event.key() == Qt.Key.Key_F5:
            self.log_entry.press_function_key("F5")
            return
        if event.key() == Qt.Key.Key_F6:
            self.log_entry.press_function_key("F6")
            return
        if event.key() == Qt.Key.Key_F7:
            self.log_entry.press_function_key("F7")
            return
        if event.key() == Qt.Key.Key_F8:
            self.log_entry.press_function_key("F8")
            return
        if event.key() == Qt.Key.Key_F9:
            self.log_entry.press_function_key("F9")
            return
        if event.key() == Qt.Key.Key_F10:
            self.log_entry.press_function_key("F10")
            return
        if event.key() == Qt.Key.Key_F11:
            self.log_entry.press_function_key("F11")
            return
        if event.key() == Qt.Key.Key_F12:
            self.log_entry.press_function_key("F12")

    def no_focus_dock_tabs(self) -> None:
        """Keep the dock tab bar out of the TAB cycle.

        We want the TAB key to exactly cycle the entry fields. QMainWindow
        shows a QTabBar for tabified dock widgets, and a QTabBar is a TAB stop
        by default. Disable that.
        """
        for tab_bar in self.findChildren(QtWidgets.QTabBar):
            tab_bar.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def event(self, event) -> bool:
        """Redo the dock tab bar's focus policy when the layout is redone.

        Whenever the layout changes, set focus policy to catch any new QTabBar
        that would be TAB-able.
        """
        if event.type() == QEvent.Type.LayoutRequest:
            self.no_focus_dock_tabs()
        return super().event(event)

    def _radio_display_name(self) -> str:
        """Return the display name of the active radio."""
        key = self._ensure_active_radio_key()
        return radio_display_name(self.pref, key)

    def _update_vfo_label(self, vfo) -> None:
        """Delegate the entry's VFO label display update."""
        entry = self.__dict__.get("log_entry")
        if entry is not None:
            entry._update_vfo_label(vfo)

    def _request_rotator_azimuth(self, azimuth: float) -> None:
        """Point the currently selected rotator at *azimuth*."""
        if self.rotator_window is not None:
            self.rotator_window.set_requested_azimuth(azimuth)

    def set_window_title(self) -> None:
        """
        Set window title based on current state.
        """
        parts = []
        if self.contest and self.contest.name:
            parts.append(self.contest.name)
        station = str(self.station.get("Call", "") or "").strip()
        operator = str(self.pref.get("current_op", "") or "").strip()
        if station:
            parts.append(station)
        if operator and operator.upper() != station.upper():
            parts.append(f"Op: {operator}")
        if self.spaceweather:
            parts.append(self.spaceweather)
        parts.append(f"Not1MM v{__version__}")
        self.setWindowTitle(" - ".join(parts))

    def update_n1mm_score(self) -> None:
        if self.n1mm and self.n1mm.send_score_packets:
            self.n1mm.send_score()

    def update_rtc_xml(self) -> None:
        """Update RTC XML"""
        if self.pref.get("send_rtc_scores", False):
            if self.contest is None:
                return
            if self.contest.SendsRTCScore and self.rtc_service is not None:
                self.rtc_service.xml = self.contest.online_score_xml()

    def new_contest_dialog(self) -> None:
        """
        Show new contest dialog.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        logger.debug("New contest Dialog")

        self.contest_dialog = NewContest(fsutils.APP_DATA_PATH, self)
        if self.current_palette:
            self.contest_dialog.setPalette(self.current_palette)
            self.contest_dialog.exchange.setPalette(self.current_palette)
            self.contest_dialog.operators.setPalette(self.current_palette)

        self.contest_dialog.accepted.connect(self.save_contest)
        self.contest_dialog.dateTimeEdit.setDate(QtCore.QDate.currentDate())
        self.contest_dialog.dateTimeEdit.setCalendarPopup(True)
        self.contest_dialog.dateTimeEdit.setTime(QtCore.QTime(0, 0))
        self.contest_dialog.power.setCurrentText("LOW")
        self.contest_dialog.station.setCurrentText("FIXED")
        self.contest_dialog.raise_()
        self.contest_dialog.activateWindow()
        self.contest_dialog.exec()

    def save_contest(self) -> None:
        """
        Save Contest to database.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        next_number = self.database.get_next_contest_nr()
        contest = {}
        contest["ContestName"] = self.contest_basename_from_dialog()
        contest["StartDate"] = self.contest_dialog.dateTimeEdit.dateTime().toString(
            "yyyy-MM-dd hh:mm:ss"
        )
        contest["OperatorCategory"] = self.contest_dialog.operator_class.currentText()
        contest["BandCategory"] = self.contest_dialog.band.currentText()
        contest["PowerCategory"] = self.contest_dialog.power.currentText()
        contest["ModeCategory"] = self.contest_dialog.mode.currentText()
        contest["OverlayCategory"] = self.contest_dialog.overlay.currentText()
        # contest['ClaimedScore'] = self.contest_dialog.
        contest["Operators"] = self.contest_dialog.operators.text()
        contest["Soapbox"] = self.contest_dialog.soapbox.toPlainText()
        contest["SentExchange"] = self.contest_dialog.exchange.text()
        contest["ContestNR"] = next_number.get("nr", 1)
        # contest['SubType'] = self.contest_dialog.
        contest["StationCategory"] = self.contest_dialog.station.currentText()
        contest["AssistedCategory"] = self.contest_dialog.assisted.currentText()
        contest["TransmitterCategory"] = self.contest_dialog.transmitter.currentText()
        # contest['TimeCategory'] = self.contest_dialog.
        logger.debug("%s", f"{contest}")
        self.database.add_contest(contest)

        self.pref["contest"] = next_number.get("nr", 1)
        Preferences.save()

        self.load_contest()

    def edit_station_settings(self) -> None:
        """
        Show settings dialog for station.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        logger.debug("Station Settings selected")

        self.settings_dialog = EditStation(fsutils.APP_DATA_PATH, self)
        if self.current_palette:
            self.settings_dialog.setPalette(self.current_palette)

        self.settings_dialog.accepted.connect(self.save_settings)
        self.settings_dialog.Call.setText(self.station.get("Call", ""))
        self.settings_dialog.Operator.setText(
            self.pref.get("current_op", "") or self.station.get("Call", "")
        )
        self.settings_dialog.Name.setText(self.station.get("Name", ""))
        self.settings_dialog.Address1.setText(self.station.get("Street1", ""))
        self.settings_dialog.Address2.setText(self.station.get("Street2", ""))
        self.settings_dialog.City.setText(self.station.get("City", ""))
        self.settings_dialog.State.setText(self.station.get("State", ""))
        self.settings_dialog.Zip.setText(self.station.get("Zip", ""))
        self.settings_dialog.Country.setText(self.station.get("Country", ""))
        self.settings_dialog.GridSquare.setText(self.station.get("GridSquare", ""))
        self.settings_dialog.CQZone.setText(str(self.station.get("CQZone", "")))
        self.settings_dialog.ITUZone.setText(str(self.station.get("IARUZone", "")))
        self.settings_dialog.License.setText(self.station.get("LicenseClass", ""))
        self.settings_dialog.Latitude.setText(str(self.station.get("Latitude", "")))
        self.settings_dialog.Longitude.setText(str(self.station.get("Longitude", "")))
        self.settings_dialog.StationTXRX.setText(self.station.get("stationtxrx", ""))
        self.settings_dialog.Power.setText(self.station.get("SPowe", ""))
        self.settings_dialog.Antenna.setText(self.station.get("SAnte", ""))
        self.settings_dialog.AntHeight.setText(self.station.get("SAntH1", ""))
        self.settings_dialog.ASL.setText(self.station.get("SAntH2", ""))
        self.settings_dialog.ARRLSection.setText(self.station.get("ARRLSection", ""))
        self.settings_dialog.RoverQTH.setText(self.station.get("RoverQTH", ""))
        self.settings_dialog.Club.setText(self.station.get("Club", ""))
        self.settings_dialog.Email.setText(self.station.get("Email", ""))
        self.settings_dialog.exec()

    def save_settings(self) -> None:
        """
        Save Station settings to database.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        mycall = self.settings_dialog.Call.text().upper()
        self.station = {}
        self.station["Call"] = mycall
        self.station["Name"] = self.settings_dialog.Name.text().title()
        self.station["Street1"] = self.settings_dialog.Address1.text().title()
        self.station["Street2"] = self.settings_dialog.Address2.text().title()
        self.station["City"] = self.settings_dialog.City.text().title()
        self.station["State"] = self.settings_dialog.State.text().upper()
        self.station["Zip"] = self.settings_dialog.Zip.text()
        self.station["Country"] = self.settings_dialog.Country.text().title()
        self.station["GridSquare"] = self.settings_dialog.GridSquare.text()
        self.station["CQZone"] = self.settings_dialog.CQZone.text()
        self.station["IARUZone"] = self.settings_dialog.ITUZone.text()
        self.station["LicenseClass"] = self.settings_dialog.License.text().title()
        self.station["Latitude"] = self.settings_dialog.Latitude.text()
        self.station["Longitude"] = self.settings_dialog.Longitude.text()
        self.station["STXeq"] = self.settings_dialog.StationTXRX.text()
        self.station["SPowe"] = self.settings_dialog.Power.text()
        self.station["SAnte"] = self.settings_dialog.Antenna.text()
        self.station["SAntH1"] = self.settings_dialog.AntHeight.text()
        self.station["SAntH2"] = self.settings_dialog.ASL.text()
        self.station["ARRLSection"] = self.settings_dialog.ARRLSection.text().upper()
        self.station["RoverQTH"] = self.settings_dialog.RoverQTH.text()
        self.station["Club"] = self.settings_dialog.Club.text()
        self.station["Email"] = self.settings_dialog.Email.text()
        self.database.add_station(self.station)
        self.refresh_station_info()
        if self.rotator_window is not None:
            self.rotator_window.set_mygrid(self.settings_dialog.GridSquare.text())
        self.settings_dialog.close()

        self.pref["current_op"] = self.settings_dialog.Operator.text().upper() or mycall
        Preferences.save()
        self.make_op_dir()

        contest_count = self.database.fetch_all_contests()
        if len(contest_count) == 0:
            self.new_contest_dialog()

    def format_serial(self, serial: str, cut: bool = True) -> str:
        """
        Pad serial number to desired length (all modes) and do CW cut numbers replacements.

        ``cut=False`` is the logged form: the plain padded serial, which is
        what belongs in the log, the database and the Cabrillo.  The cut
        numbers are only what goes over the air.
        """

        serial = serial.lstrip("0")
        if cut and self.radio_state.get("mode") == "CW":
            serial = (
                serial.replace("1", self.pref.get("cwserial_1", "1"))
                .replace("9", self.pref.get("cwserial_9", "9"))
                .replace("0", self.pref.get("cwserial_0", "0"))
            )
            padding = self.pref.get("cwpaddingchar", "T")
        else:
            padding = "0"
        serial = serial.rjust(self.pref.get("cwpaddinglength", 3), padding)
        return serial

    def format_rst(self, rst: str, cut: bool = True) -> str:
        """
        Apply CW cut numbers to RST sent.

        ``cut=False`` is the logged form: the report as the operator set it.
        """

        if cut and self.radio_state.get("mode") == "CW":
            # Only send "E" if the full report is 599, we shouldn't end up with
            # something mixed like "E8N"
            if self.pref.get("cwsentrst", "5NN") == "ENN" and rst == "599":
                return "ENN"
            if self.pref.get("cwsentrst", "5NN") in ("5NN", "ENN"):
                return rst.replace("9", "N")
        return rst

    def ptt_on(self) -> None:
        """
        Turn on ptt for rig.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        logger.debug("PTT On")

        if self.rig_control:
            # self.log_entry.leftdot.setPixmap(self.greendot)
            # app.processEvents()
            self.rig_control.ptt_on()

    def ptt_off(self) -> None:
        """
        Turn off ptt for rig.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        logger.debug("PTT Off")
        if self.rig_control:
            # self.log_entry.leftdot.setPixmap(self.reddot)
            # app.processEvents()
            self.rig_control.ptt_off()

    def apply_preferences(self) -> None:
        """
        Apply current preferences to subsystems (database, radio, CW, RTC, N1MM, ...).

        Called once at startup and again after the Settings dialog closes.
        Preferences.load() must have been called first.
        """

        logger.debug("apply_preferences")

        # open database as the first thing we do so other threads can use it
        self.dbname = fsutils.USER_DATA_PATH / self.pref.get(
            "current_database", "ham.db"
        )
        self.database = DataBase(
            self.dbname,
            fsutils.APP_DATA_PATH,
            current_contest=self.pref.get("contest", None),
        )

        self.log_entry.apply_cw_preferences()

        if self.pref.get("command_buttons", False) is True:
            self.actionCommand_Buttons_2.setChecked(True)
        else:
            self.actionCommand_Buttons_2.setChecked(False)

        if self.pref.get("cw_macros", False) is True:
            self.actionCW_Macros.setChecked(True)
        else:
            self.actionCW_Macros.setChecked(False)

        if self.pref.get("bands_modes", False) is True:
            self.actionMode_and_Bands.setChecked(True)
        else:
            self.actionMode_and_Bands.setChecked(False)

        cmd = {}
        cmd["cmd"] = "REFRESH_LOOKUP"
        if self.lookup_service:
            self.lookup_service.msg_from_main(cmd)

        try:
            if self.rtc_thread.isRunning():
                self.rtc_service.time_to_quit = True
                self.rtc_thread.quit()
                self.rtc_thread.wait(1000)

        except (RuntimeError, AttributeError):
            ...

        self.rtc_service = None

        self.send_rtc_scores = self.pref.get("send_rtc_scores", False)
        self.rtc_url = self.pref.get("rtc_url", "")
        self.rtc_user = self.pref.get("rtc_user", "")
        self.rtc_pass = self.pref.get("rtc_pass", "")
        self.rtc_interval = self.pref.get("rtc_interval", 2)

        if self.pref.get("send_rtc_scores", False) is True:
            self.rtc_service = RTCService()
            self.rtc_service.moveToThread(self.rtc_thread)
            self.rtc_thread.started.connect(self.rtc_service.run)
            self.rtc_thread.finished.connect(self.rtc_service.deleteLater)
            self.rtc_thread.start()
            self.rtc_service.rtc_callback.connect(self.rtc_response)

        self.fldigi_util = FlDigi_Comm()
        self._apply_active_radio()

        self.n1mm = None
        if self.pref.get("send_n1mm_packets", False):
            try:
                self.n1mm = N1MM(
                    self.pref.get("n1mm_radioport", "127.0.0.1:12060"),
                    self.pref.get("n1mm_contactport", "127.0.0.1:12061"),
                    self.pref.get("n1mm_lookupport", "127.0.0.1:12060"),
                    self.pref.get("n1mm_scoreport", "127.0.0.1:12060"),
                )
            except ValueError:
                logger.warning("%s", f"{ValueError}")
            self.n1mm.send_radio_packets = self.pref.get("send_n1mm_radio", False)
            self.n1mm.send_contact_packets = self.pref.get("send_n1mm_contact", False)
            self.n1mm.send_lookup_packets = self.pref.get("send_n1mm_lookup", False)
            self.n1mm.send_score_packets = self.pref.get("send_n1mm_score", False)
            self.n1mm.radio_info["StationName"] = self.pref.get("n1mm_station_name", "")

        if self.pref.get("useserver", False):
            self.server_channel = Multicast(
                multicast_group=self.pref.get("multicast_group", "239.1.1.1"),
                multicast_port=self.pref.get("multicast_port", 2239),
                interface_ip=self.pref.get("interface_ip", "0.0.0.0"),
            )
            self.server_channel.ready_read_connect(self.server_message)

        self.log_entry.show_command_buttons()
        self.log_entry.show_CW_macros()

        self.log_entry.configure_band_modes()

        self.use_call_history = self.pref.get("use_call_history", False)
        self.log_entry.set_call_history_visible(self.use_call_history)
        self.use_esm = self.pref.get("use_esm", False)
        self.log_entry.update_esm_dict()

        self.update_rtc_xml()

        self.log_entry.set_server_icon(
            self.pref.get("useserver", False) is True, self.redserver
        )

        if isinstance(self.rotator_window, RotatorWindow):
            self.rotator_window.refresh_config()
        if isinstance(self.cluster_window, ClusterWindow):
            self.cluster_window.refresh_config()

        # widgets outside the settings window
        sync_vfos = self.pref.get("synchronize_vfos", False)
        self.actionSynchronize_VFOs.setChecked(sync_vfos)
        if self.rig_control is not None:
            self.rig_control.set_sync_vfos(sync_vfos)

    def rtc_response(self, response: dict) -> None:
        print(f"{response=}")

    def cw_macros_state_changed(self) -> None:
        """
        Menu item to show/hide macro buttons.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        self.pref["cw_macros"] = self.actionCW_Macros.isChecked()
        Preferences.save()
        self.log_entry.show_CW_macros()

    def _is_phone_mode(self) -> bool:
        """Return True when the current operating mode is phone/voice."""
        return self.current_mode == "SSB" or self.radio_state.get("mode") in (
            "LSB",
            "USB",
            "SSB",
            "FM",
            "AM",
        )

    def command_buttons_state_change(self) -> None:
        """
        Menu item to show/hide command buttons

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        self.pref["command_buttons"] = self.actionCommand_Buttons_2.isChecked()
        Preferences.save()
        self.log_entry.show_command_buttons()

    def is_floatable(self, item: str) -> bool:
        """
        Check to see if string can be a float.

        Parameters
        ----------
        item : str
        The string to test.

        Returns
        -------
        bool
        True if string can be a float, False otherwise.
        """

        if item.isnumeric():
            return True
        try:
            _test = float(item)
        except ValueError:
            return False
        return True

    def change_freq(self, stripped_text: str) -> None:
        """
        Change Radios VFO to given frequency in Khz.

        Parameters
        ----------
        stripped_text: str

        Stripped of any spaces.

        Returns
        -------
        None
        """

        vfo = float(stripped_text)
        vfo = round(vfo * 1000)

        if self.rig_control:
            self.rig_control.set_vfo(vfo)
            return

        band = getband(str(vfo))
        band_changed = self.radio_state.get("band", "") != band
        self.log_entry.set_band_indicator(band)
        self.radio_state["vfoa"] = vfo
        self.radio_state["band"] = band
        self.log_entry.contact["Band"] = self.radio_state["logged_band"]
        self.set_window_title()
        self.log_entry.clearinputs()
        if band_changed:
            self.mark_multiplier_windows_dirty()

        cmd = {}
        cmd["cmd"] = "RADIO_STATE"
        cmd["band"] = band
        cmd["vfoa"] = vfo
        if self.bandmap_window:
            self.bandmap_window.msg_from_main(cmd)

    def change_mode(self, mode: str, intended_freq: int | None = None) -> None:
        """
        Change mode to given mode.
        Send the new mode to the rig control.
        Set the band indicator.
        Set the window title.
        Clear the inputs.
        Read the CW macros.

        Parameters
        ----------
        mode : str
        Mode to change to.

        Returns
        -------
        None
        """
        if mode in ("CW", "CW-U", "CW-L", "CWR"):
            if self.rig_control:
                if self.rig_control.online:
                    self.rig_control.set_mode(self.rig_control.last_cw_mode)
                    if self._radio_cw_type() == "cat" and self.rig_control is not None:
                        self.log_entry.cwspeed_spinbox_changed()
                        self.rig_control.set_cw_send(True)
            else:
                self.setmode("CW")
                self.radio_state["mode"] = "CW"
                band = getband(str(self.radio_state.get("vfoa", "0.0")))
                self.log_entry.set_band_indicator(band)
            self.set_window_title()
            self.log_entry.clearinputs()
            self.macros.read()
            return
        if mode in (
            "DIGI-U",
            "DIGI-L",
            "RTTY",
            "RTTY-R",
            "LSB-D",
            "USB-D",
            "AM-D",
            "FM-D",
        ):
            if self.rig_control:
                if self.rig_control.online:
                    self.rig_control.set_mode(self.rig_control.last_data_mode)
            else:
                self.radio_state["mode"] = "RTTY"
            self.setmode("RTTY")
            band = getband(str(self.radio_state.get("vfoa", "0.0")))
            self.log_entry.set_band_indicator(band)
            self.set_window_title()
            self.log_entry.clearinputs()
            self.macros.read()
            return
        if mode in ("FM", "NFM"):
            self.radio_state["mode"] = "FM"
            if self.rig_control and self.rig_control.online:
                self.rig_control.set_mode("FM")
            self.setmode("FM")
            band = getband(str(self.radio_state.get("vfoa", "0.0")))
            self.log_entry.set_band_indicator(band)
            self.set_window_title()
            self.log_entry.clearinputs()
            self.macros.read()
            return
        if mode == "SSB":
            if intended_freq:
                freq = intended_freq
            else:
                freq = int(self.radio_state.get("vfoa", 0))

            if freq > 10000000:
                self.radio_state["mode"] = "USB"
            else:
                self.radio_state["mode"] = "LSB"

            if self.rig_control:
                if self.rig_control.online:
                    self.rig_control.set_mode(self.radio_state.get("mode"))
            else:
                self.setmode("SSB")
                band = getband(str(self.radio_state.get("vfoa", "0.0")))
                self.log_entry.set_band_indicator(band)
            self.set_window_title()
            self.log_entry.clearinputs()
            self.macros.read()
            return
        if mode in ["AM", "FM", "LSB", "USB"]:
            if self.rig_control:
                if self.rig_control.online:
                    self.rig_control.set_mode(mode)
            else:
                self.setmode(mode)
                band = getband(str(self.radio_state.get("vfoa", "0.0")))
                self.log_entry.set_band_indicator(band)
            self.set_window_title()
            self.log_entry.clearinputs()
            self.macros.read()

    def setmode(self, mode: str) -> None:
        """Call when the mode changes."""
        if mode in ("CW", "CW-U", "CW-L", "CWR", "CW-R"):
            if self.current_mode != "CW":
                self.current_mode = "CW"
                if self.contest and self.contest.name != "QSO_PARTY_SN":
                    self.log_entry.set_rst("599")
                    self.macros.read()
                    if (
                        self.contest.name == "ICWC Medium Speed Test"
                        and self.log_entry.callsign.text()
                    ):
                        self.log_entry.check_callsign(self.log_entry.callsign.text())
                self.log_entry.show_CW_macros()
                self.log_entry.configure_band_modes()
            return

        if mode in ("FM", "NFM"):
            if self.current_mode != "FM":
                self.current_mode = "FM"
                if self.contest and self.contest.name != "QSO_PARTY_SN":
                    self.log_entry.set_rst("59")
                self.macros.read()
                self.log_entry.show_CW_macros()
                self.log_entry.configure_band_modes()
            return
        if mode in ("LSB", "USB", "SSB", "AM"):
            if self.current_mode != "SSB":
                self.current_mode = "SSB"
                if self.contest and self.contest.name != "QSO_PARTY_SN":
                    self.log_entry.set_rst("59")
                self.macros.read()
                self.log_entry.show_CW_macros()
                self.log_entry.configure_band_modes()
            return

        if (
            mode
            in (
                "FT8",
                "FT4",
                "RTTY",
                "PSK31",
                "FSK441",
                "MSK144",
                "JT65",
                "JT9",
                "Q65",
                "PKTUSB",
                "PKTLSB",
                "DIGI-U",
                "DIGI-L",
            )
            and self.current_mode != "RTTY"
        ):
            self.current_mode = "RTTY"
            if self.contest and self.contest.name != "QSO_PARTY_SN":
                self.log_entry.set_rst("599")
            self.macros.read()
            self.log_entry.show_CW_macros()
            self.log_entry.configure_band_modes()

    # TODO
    def get_rover(self) -> None:
        self.rover_dialog = Rove(fsutils.APP_DATA_PATH)

        if self.current_palette:
            self.rover_dialog.setPalette(self.current_palette)

        self.rover_dialog.accepted.connect(self.new_rov)
        self.rover_dialog.open()

    def new_rov(self):
        if self.rover_dialog.NewLocation.text():
            self.RoverLocation = self.rover_dialog.NewLocation.text().upper()
            logger.debug("New RoverLocation: %s", self.RoverLocation)
        self.rover_dialog.close()

    def make_op_dir(self) -> None:
        """
        Create OP directory if it does not exist.
        Copy the phonetic files to the new directory.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        if current_op := self.pref.get("current_op", ""):
            op_path = fsutils.USER_DATA_PATH / current_op.replace("/", "-")
            logger.debug("op_path: %s", str(op_path))
            if op_path.is_dir() is False:
                logger.debug("Creating Op Directory: %s", str(op_path))
                os.mkdir(str(op_path))
            if op_path.is_dir():
                source_path = fsutils.APP_DATA_PATH / "phonetics"
                logger.debug("source_path: %s", str(source_path))
                for child in source_path.iterdir():
                    destination_file = op_path / child.name
                    if destination_file.is_file() is False:
                        logger.debug("Destination: %s", str(destination_file))
                        destination_file.write_bytes(child.read_bytes())

    def _radio_housekeeping(self) -> None:
        """Periodic UI work that does not depend on VFO state changing."""
        now = datetime.datetime.now(tz=datetime.UTC)
        self.log_entry.radio_housekeeping(now)
        if now > self.server_seen:
            self.log_entry.set_server_icon_pixmap(self.redserver)
        self._send_bandmap_state()

    def _send_bandmap_state(self) -> None:
        """Compatibility update for the bandmap until it consumes VFO signals."""
        if not self.bandmap_window:
            return
        vfo = self._active_vfo()
        if vfo is None or vfo.freq <= 0:
            return
        self.bandmap_window.msg_from_main(
            {
                "cmd": "RADIO_STATE",
                "band": vfo.band,
                "vfoa": str(vfo.freq),
                "mode": vfo.mode,
                "bw": str(vfo.bw),
            }
        )

    def _update_radio_icon(self, vfo) -> None:
        if self.rig_control is None:
            return
        if self.rig_control.interface == "fake":
            self.set_radio_icon(0)
        elif not vfo.is_online:
            self.set_radio_icon(1)
        else:
            self.set_radio_icon(2)

    def _unbind_active_vfo(self) -> None:
        vfo = self._bound_vfo
        if vfo is None:
            return
        for vfo_signal, slot in (
            (vfo.freq_change, self._on_active_vfo_freq_change),
            (vfo.band_change, self._on_active_vfo_band_change),
            (vfo.mode_change, self._on_active_vfo_mode_change),
            (vfo.bw_change, self._on_active_vfo_bw_change),
            (vfo.online, self._on_active_vfo_online),
        ):
            try:
                vfo_signal.disconnect(slot)
            except (TypeError, RuntimeError):
                ...
        self._bound_vfo = None

    def _bind_active_vfo(self, vfo) -> None:
        self._bound_vfo = vfo
        vfo.freq_change.connect(self._on_active_vfo_freq_change)
        vfo.band_change.connect(self._on_active_vfo_band_change)
        vfo.mode_change.connect(self._on_active_vfo_mode_change)
        vfo.bw_change.connect(self._on_active_vfo_bw_change)
        vfo.online.connect(self._on_active_vfo_online)

    def _on_vfos_changed(self) -> None:
        if self.rig_control is not None:
            self.vfo = self.rig_control.vfos
        self._update_vfo_label(self._active_vfo())

    def _on_active_vfo_changed(self, _old, new) -> None:
        self._unbind_active_vfo()
        if new is None:
            self._update_vfo_label(None)
            return
        self._bind_active_vfo(new)
        self._refresh_from_active_vfo(new)

    def _refresh_from_active_vfo(self, vfo) -> None:
        """Project a newly selected VFO without treating selection as a QSY."""
        if vfo.mode:
            self._apply_vfo_mode(vfo.mode)
        if vfo.freq > 0:
            self.log_entry.contact["Band"] = vfo.logged_band
            self.update_band_memory(
                self._vfo_memory_key(vfo), str(vfo.freq), band=vfo.band
            )
        self._active_vfo_band = vfo.band
        self.log_entry.set_band_indicator(vfo.band)
        self._update_radio_icon(vfo)
        self._update_vfo_label(vfo)
        if vfo.freq > 0 or vfo.mode:
            self._publish_active_vfo(vfo)

    def _apply_vfo_mode(self, mode: str) -> None:
        if not mode or "set_freq:" in mode or mode.isnumeric():
            return
        if mode in ("CW", "CW-U", "CW-L", "CWR"):
            self.setmode(mode)
        elif mode in ("FM", "NFM"):
            self.setmode("FM")
        elif mode in ("LSB", "USB", "AM"):
            self.setmode("SSB")
        elif mode in (
            "RTTY",
            "RTTY-R",
            "LSB-D",
            "USB-D",
            "AM-D",
            "FM-D",
            "DIGI-U",
            "DIGI-L",
            "DIG",
            "RTTYR",
            "PKTLSB",
            "PKTUSB",
            "FSK",
            "PKT",
        ):
            self.setmode("RTTY")

    def _publish_active_vfo(self, vfo) -> None:
        """Update titles, N1MM, server state and the bandmap compatibility path."""
        try:
            logger.debug(
                "VFO %s: %s  MODE: %s BW: %s",
                vfo.id,
                vfo.freq,
                vfo.mode,
                vfo.bw,
            )
            self._update_vfo_label(vfo)
            self.set_window_title()
            if self.n1mm:
                freq = str(vfo.freq)
                self.n1mm.radio_info["Freq"] = freq[:-1]
                self.n1mm.radio_info["TXFreq"] = freq[:-1]
                self.n1mm.radio_info["Mode"] = vfo.mode
                self.n1mm.radio_info["OpCall"] = self.pref.get("current_op", "")
                self.n1mm.radio_info["IsRunning"] = str(self.log_entry.run_state)
                if self.n1mm.send_radio_packets:
                    self.n1mm.send_radio()
            if self.pref.get("useserver", False) is True:
                try:
                    self.server_channel.send_as_json(
                        {
                            "cmd": "STATION_STATE",
                            "Band": vfo.band,
                            "Mode": vfo.mode,
                            "NetBiosName": socket.gethostname(),
                            "Operator": self.pref.get("current_op", ""),
                        }
                    )
                except OSError as err:
                    logger.warning("%s", err)
            self._send_bandmap_state()
        except TypeError as err:
            logger.debug("%s", err)

    def _on_active_vfo_freq_change(self, freq: int) -> None:
        vfo = self._active_vfo()
        if vfo is None or vfo is not self._bound_vfo:
            return
        if (
            self.pref.get("sandpqsy") is True
            and not self.log_entry.run_state
            and max(int(freq), self.log_entry.sandpfreq)
            - min(int(freq), self.log_entry.sandpfreq)
            > 500
        ):
            self.log_entry.clearinputs()
        if (
            self.pref.get("run_to_sp_on_qsy", False) is True
            and self.log_entry.run_state
            and self.cq_freq
            and abs(int(freq) - self.cq_freq) > 500
        ):
            self.log_entry.set_running(False)
        self.log_entry.contact["Band"] = vfo.logged_band
        self.log_entry.set_band_indicator(vfo.band)
        self._update_vfo_label(vfo)
        self.update_band_memory(self._vfo_memory_key(vfo), str(vfo.freq), band=vfo.band)
        self._publish_active_vfo(vfo)

    def _on_active_vfo_band_change(self, band: str) -> None:
        vfo = self._active_vfo()
        if vfo is None or vfo is not self._bound_vfo:
            return
        if self._active_vfo_band != band:
            self._active_vfo_band = band
            self.log_entry.set_band_indicator(band)
            self.mark_multiplier_windows_dirty()

    def _on_active_vfo_mode_change(self, mode: str) -> None:
        vfo = self._active_vfo()
        if vfo is None or vfo is not self._bound_vfo:
            return
        self._apply_vfo_mode(mode)
        self.log_entry.set_band_indicator(vfo.band)
        self._update_vfo_label(vfo)
        if vfo.freq > 0:
            self.update_band_memory(
                self._vfo_memory_key(vfo), str(vfo.freq), band=vfo.band
            )
        self._publish_active_vfo(vfo)

    def _on_active_vfo_bw_change(self, _bw: int) -> None:
        vfo = self._active_vfo()
        if vfo is None or vfo is not self._bound_vfo:
            return
        self._publish_active_vfo(vfo)

    def _on_active_vfo_online(self, _online: bool) -> None:
        vfo = self._active_vfo()
        if vfo is None or vfo is not self._bound_vfo:
            return
        self._update_radio_icon(vfo)
        self._update_vfo_label(vfo)

    def setup_language_menu(self) -> None:
        """Populate the Language menu with one checkable action per language."""
        self.language_actions = {}
        language_group = QtGui.QActionGroup(self)
        language_group.setExclusive(True)
        current = self.pref.get("language", "en_US")
        for code, name in available_languages():
            action = QtGui.QAction(name, self)
            action.setCheckable(True)
            action.setChecked(code == current)
            action.triggered.connect(
                lambda checked=False, c=code: self.change_language(c)
            )
            language_group.addAction(action)
            self.language_actions[code] = action
            self.menuLanguage.addAction(action)

    def change_language(self, code: str) -> None:
        """Switch the interface language immediately, without a restart."""
        if self.pref.get("language", "en_US") == code:
            return
        self.pref["language"] = code
        Preferences.save()
        install_language(app, code)
        retranslate_all()
        self.log_entry_window.retranslate()
        self.macros.read()
        self.retranslate_contest_labels()
        for key, action in self.language_actions.items():
            action.setChecked(key == code)
        self.set_window_title()

    def retranslate_contest_labels(self) -> None:
        """Re-apply the active contest plugin's field labels.

        retranslate_all() restores the main.ui default label texts, so after a
        language switch the loaded contest's exchange labels are set again.
        """
        contest = getattr(self, "contest", None)
        if contest is None or not hasattr(contest, "interface"):
            return
        try:
            contest.interface(self.log_entry)
        except AttributeError as exc:
            logger.warning("Could not re-apply plugin interface: %s", exc)

    def generate_adif(self) -> None:
        """
        Calls the contest ADIF file generator.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        # https://www.adif.org/315/ADIF_315.htm
        logger.debug("******ADIF*****")
        self.contest.adif()

    def generate_edi(self) -> None:
        """
        Calls the contest EDI file generator.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        logger.debug("******EDI*****")
        plugin_common.generate_edi(self)

    def generate_cabrillo(self, file_encoding: str) -> None:
        """
        Calls the contest Cabrillo file generator. Maybe.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        logger.debug("******Cabrillo*****")
        plugin_common.generate_cabrillo(self, file_encoding)

    def import_adif(self) -> None:
        """
        Calls the contest ADIF file importer.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        # https://www.adif.org/315/ADIF_315.htm
        logger.debug("******ADIF IMPORT*****")
        plugin_common.import_adif(self)

    def load_fonts_from_dir(self, directory: str) -> str:
        """
        Well it loads fonts from a directory...

        Parameters
        ----------
        directory : str
        The directory to load fonts from.

        Returns
        -------
        set
        A set of font families installed in the directory.
        """
        font_families = set()
        for _fi in QDir(directory).entryInfoList(["*.ttf", "*.woff", "*.woff2"]):
            _id = QFontDatabase.addApplicationFont(_fi.absoluteFilePath())
            font_families |= set(QFontDatabase.applicationFontFamilies(_id))
        result = {max(font_families, key=len)}
        return next(iter(result))


def is_flatpak() -> bool:
    return "FLATPAK_ID" in os.environ


def install_icons() -> None:
    """Install icons"""

    if sys.platform == "linux" and not is_flatpak():
        os.system(
            "xdg-icon-resource install --size 32 --context apps --mode user "
            f"{fsutils.APP_DATA_PATH}/k6gte.not1mm-32.png k6gte-not1mm"
        )
        os.system(
            "xdg-icon-resource install --size 64 --context apps --mode user "
            f"{fsutils.APP_DATA_PATH}/k6gte.not1mm-64.png k6gte-not1mm"
        )
        os.system(
            "xdg-icon-resource install --size 128 --context apps --mode user "
            f"{fsutils.APP_DATA_PATH}/k6gte.not1mm-128.png k6gte-not1mm"
        )
        os.system(
            f"xdg-desktop-menu install {fsutils.APP_DATA_PATH}/k6gte-not1mm.desktop"
        )
        QtGui.QGuiApplication.setDesktopFileName("k6gte-not1mm")


def wait_for_expose(window: QtWidgets.QWidget, timeout_ms: int = 1000) -> None:
    """Block in a local event loop until *window* is exposed, or timeout.

    On Wayland the first frame cannot be committed until the compositor
    answers the initial surface configure, and that reply only arrives
    while events are being processed.  A single processEvents() returns
    before the reply has had a chance to arrive, so a splash shown that
    way stays unpainted while MainWindow() blocks the main thread.
    """
    handle = window.windowHandle()
    if handle is None or handle.isExposed():
        return
    loop = QtCore.QEventLoop()
    poll = QtCore.QTimer()
    poll.setInterval(10)
    deadline = time.monotonic() + timeout_ms / 1000

    def check() -> None:
        if handle.isExposed() or time.monotonic() >= deadline:
            loop.quit()

    poll.timeout.connect(check)
    poll.start()
    loop.exec()
    poll.stop()


def run() -> None:
    """
    Main Entry
    """

    pixmap = QPixmap(f"{os.fspath(fsutils.APP_DATA_PATH)}/splash.png")
    splash = QSplashScreen(pixmap)

    install_icons()
    splash.show()
    splash.showMessage(
        "Starting Not1MM... good DX!",
        alignment=Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignCenter,
        color=QColor(255, 255, 0),
    )
    QCoreApplication.processEvents()
    wait_for_expose(splash)

    # Install the interface translator before any widgets are built so the
    # chosen language applies to everything shown on screen.
    pref = Preferences.load()
    install_language(app, pref.get("language", "en_US"))

    # families = load_fonts_from_dir(os.fspath(fsutils.APP_DATA_PATH))
    # logger.info(f"font families {families}")
    window = MainWindow()
    window.log_entry.callsign.setFocus()
    window.show()
    wait_for_expose(window)

    # Ctrl-C (and SIGTERM) must not raise inside a Qt slot: PyQt turns an
    # unhandled exception in a slot into qFatal(), which aborts the process
    # before closeEvent()/_shutdown() can run.  Queue the normal close, and
    # tick a no-op timer so the interpreter services the Python handler while
    # Qt is idle.
    def close_on_signal(*_args) -> None:
        QtCore.QTimer.singleShot(0, window.close)

    signal.signal(signal.SIGINT, close_on_signal)
    signal.signal(signal.SIGTERM, close_on_signal)
    signal_timer = QtCore.QTimer(window)
    signal_timer.timeout.connect(lambda: None)
    signal_timer.start(200)

    logger.debug(
        f"\nResolved OS file system paths:\nAPP_DATA_PATH {fsutils.APP_DATA_PATH}\nMODULE_PATH {fsutils.MODULE_PATH}\nUSER_DATA_PATH {fsutils.USER_DATA_PATH}\nCONFIG_PATH {fsutils.CONFIG_PATH}\nLOG_FILE {fsutils.LOG_FILE}"
    )
    splash.finish(window)
    sys.exit(app.exec())


DEBUG_ENABLED = False
if Path("./debug").exists() or os.environ.get("DEBUG", False):
    DEBUG_ENABLED = True

# not "not1mm" so we can enable debug logging for only the main window
logger = logging.getLogger("not1mm.__main__")
logging.basicConfig(
    level=logging.DEBUG if DEBUG_ENABLED else logging.CRITICAL,
    format="[%(asctime)s] %(levelname)s %(name)s - %(funcName)s Line %(lineno)d: %(message)s",
    handlers=[
        RotatingFileHandler(fsutils.LOG_FILE, maxBytes=10490000, backupCount=20),
        logging.StreamHandler(),
    ],
)
logging.getLogger("PyQt6.uic.uiparser").setLevel("INFO")
logging.getLogger("PyQt6.uic.properties").setLevel("INFO")

app = QtWidgets.QApplication(sys.argv)

if sys.platform == "darwin":
    app.setWindowIcon(QIcon(f"{fsutils.APP_DATA_PATH}/macosicon.png"))
else:
    app.setWindowIcon(QIcon(f"{fsutils.APP_DATA_PATH}/k6gte.not1mm-128.png"))

if __name__ == "__main__":
    run()
