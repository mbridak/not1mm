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
    QPushButton,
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
from not1mm.lib.fields import Fields, binding_contexts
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
    vfo_memory_key,
)
from not1mm.lib.select_contest import SelectContest
from not1mm.lib.settings import Settings
from not1mm.lib.spots import Spots
from not1mm.lib.super_check_partial import SCP
from not1mm.lib.version import __version__
from not1mm.lib.versiontest import VersionTest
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
    contact: typing.ClassVar = {}
    contest = None
    contest_settings: typing.ClassVar = {}
    pref: typing.ClassVar = {}
    station: typing.ClassVar = {}
    spaceweather = ""
    current_mode = ""
    cw = None
    run_state = False
    about_dialog = None
    settings_dialog = None
    edit_keys_dialog = None
    contest_dialog = None
    configuration_dialog = None
    dbname = fsutils.USER_DATA_PATH, "/ham.db"
    _bound_vfo = None
    _active_vfo_band = None
    band_memory_key: typing.ClassVar = {}
    cw_entry_visible = False
    last_focus = None
    oldtext = ""
    text_color = QColorConstants.Black
    current_palette = None
    spot_colors = None
    use_esm = False
    use_call_history = False
    esm_dict: typing.ClassVar = {}
    # Callsign that was last sent via the ESM "His Call" macro in Run mode,
    # used to detect a busted-call correction so it can be resent ahead of
    # the QRZ/TU macro. See process_esm() in the contest plugins.
    esm_call_sent = ""
    sandpfreq = 0
    # The radio poll can read cq_freq before __init__ sets it.
    cq_freq = None
    # Call of the bandmap spot near the VFO, space on empty callsign takes it.
    spot_near = ""
    current_sn = None
    # Starts false and is set true when runtime output-device checks succeed.
    voice_output_available = False
    # The entry widget that last took focus, for the ESM state machine.
    current_widget_object = None

    # -- the entry window's old widget names --------------------------------
    # The exchange boxes are built from the contest's declaration now (see
    # not1mm/lib/fields.py); the callsign comes from main.ui.  These aliases
    # keep the rest of this file and the plugins working until every plugin
    # has been moved to parent.fields.<Name>.
    # (load_ui() walks dir(MainWindow) and evaluates every property, so these
    # return None until __init__ has built the fields.)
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

    @property
    def callsign(self) -> QtWidgets.QLineEdit | None:
        fields = self.__dict__.get("fields")
        return fields.callsign if fields is not None else None

    def extra_edits(self) -> tuple:
        """The exchange boxes that are not the sent/received reports."""
        fields = self.__dict__.get("fields")
        if fields is None:
            return ()
        return tuple(
            field.edit for field in fields if field.spec.column not in ("SNT", "RCV")
        )

    @property
    def exch_label(self):
        fields = self.__dict__.get("fields")
        if fields is None:
            return None
        field = fields.last_field()
        return field.label if field is not None else None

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

    auto_cq = False
    auto_cq_then = datetime.datetime.now(tz=datetime.UTC)
    auto_cq_time = datetime.datetime.now(tz=datetime.UTC)
    auto_cq_delay = 15000

    server_commands: typing.ClassVar = []

    def debug_logging_triggered(self):
        """The callback for the per-module debugging menu actions"""
        action = self.sender()
        level = logging.DEBUG if action.isChecked() else logging.NOTSET
        action.logger.setLevel(level)

    def __init__(self):
        super().__init__()
        logger.info("MainWindow: __init__")

        self.setCorner(Qt.Corner.TopRightCorner, Qt.DockWidgetArea.RightDockWidgetArea)
        self.setCorner(
            Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.RightDockWidgetArea
        )
        self.setCorner(Qt.Corner.TopLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea)
        self.setCorner(Qt.Corner.BottomLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea)
        self.fontfamily = self.load_fonts_from_dir(os.fspath(fsutils.APP_DATA_PATH))
        load_ui(self, fsutils.APP_DATA_PATH / "main.ui")

        # Add menu actions to enable debugging per module
        for name in sorted(logging.root.manager.loggerDict):
            if not name.startswith("not1mm"):
                continue
            action = self.menuDebug.addAction(name, self.debug_logging_triggered)
            action.setCheckable(True)
            action.logger = logging.getLogger(name)  # store logger for callback

        # The exchange boxes come from the loaded contest's declaration; the
        # callsign is built here too, replacing main.ui's placeholder, so the
        # TAB cycle is cw_entry -> callsign -> exchange (see fields.py).  The
        # row is rebuilt when a contest with different boxes is loaded.
        # Fields takes the entry font from main.ui's callsign box, so the row
        # keeps the font the designer shows (the box is recreated, not edited).
        self.fields = Fields(self.horizontalLayout, self.CallSignTextFrame)
        self._sync_callsign_widgets()
        self.tray_icon = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            print("System tray not available for this system")
        else:
            self.tray_icon = QSystemTrayIcon()
            self.tray_icon.setIcon(
                QIcon(str(fsutils.APP_DATA_PATH / "k6gte.not1mm-32.png"))
            )
            self.tray_icon.setVisible(True)

        self.fkey_widgets = {
            "F1": self.F1,
            "F2": self.F2,
            "F3": self.F3,
            "F4": self.F4,
            "F5": self.F5,
            "F6": self.F6,
            "F7": self.F7,
            "F8": self.F8,
            "F9": self.F9,
            "F10": self.F10,
            "F11": self.F11,
            "F12": self.F12,
        }
        self.macros = Macros(self)

        if sys.platform == "darwin":
            QApplication.setStyle("Fusion")
            def_font_size = 13

            QApplication.instance().setFont(
                QFont(self.fontfamily, 12, QFont.Weight.Thin)
            )
            for fkey in self.fkey_widgets.values():
                fkey.setFont(QFont(self.fontfamily, def_font_size, QFont.Weight.Thin))
            self.radioButton_run.setFont(
                QFont(self.fontfamily, def_font_size, QFont.Weight.Thin)
            )
            self.radioButton_sp.setFont(
                QFont(self.fontfamily, def_font_size, QFont.Weight.Thin)
            )
            self.cw_speed.setFont(
                QFont(self.fontfamily, def_font_size, QFont.Weight.Thin)
            )
            self.fields.apply_font(self.fontfamily, def_font_size, 20)
            self.heading_distance.setFont(
                QFont(self.fontfamily, def_font_size, QFont.Weight.Thin)
            )
            self.history_info.setFont(
                QFont(self.fontfamily, def_font_size, QFont.Weight.Thin)
            )
            self.dx_entity.setFont(
                QFont(self.fontfamily, def_font_size, QFont.Weight.Thin)
            )
            self.score.setFont(QFont(self.fontfamily, def_font_size, QFont.Weight.Thin))

            self.dupe_indicator.setFont(QFont(self.fontfamily, 20, QFont.Weight.Thin))

        self.history_info.hide()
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
            self.horizontalLayout.addWidget(self.utc_clock)
        else:
            self.menuBar().setCornerWidget(self.utc_clock, Qt.Corner.TopRightCorner)
        self.utc_clock_timer = QtCore.QTimer()
        self.utc_clock_timer.setSingleShot(True)
        self.utc_clock_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.utc_clock_timer.timeout.connect(self.update_utc_clock)
        self.update_utc_clock()
        self.cw_entry.hide()
        self.leftdot.hide()
        self.cwprogressBar.hide()
        self.rightdot.hide()
        self.n1mm = N1MM()
        self.server_channel = Multicast(
            multicast_group="239.1.1.1", multicast_port=2239, interface_ip="0.0.0.0"
        )
        self.server_channel.ready_read_connect(self.server_message)
        self.ft8 = FT8Watcher()
        self.ft8.set_callback(None)
        self.mscp = SCP(fsutils.APP_DATA_PATH)
        self.next_field = self.fields.last_edit()
        self._show_contact_status(None)

        self.cw_speed.valueChanged.connect(self.cwspeed_spinbox_changed)

        self.cw_entry.textChanged.connect(self.handle_text_change)
        self.cw_entry.returnPressed.connect(self.toggle_cw_entry)
        self.cw_entry.installEventFilter(self)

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
            lambda x: not1mm.actions.SHOW_HOTKEYS(self)
        )
        self.actionEdit_Keys.triggered.connect(lambda x: not1mm.actions.EDIT_KEYS(self))
        self.actionHelp.triggered.connect(self.show_help_dialog)
        self.actionUpdate_CTY.triggered.connect(self.check_for_new_cty)
        self.actionUpdate_MASTER_SCP.triggered.connect(self.update_masterscp)
        self.actionQuit.triggered.connect(self.quit_app)

        self.radioButton_run.clicked.connect(self.run_sp_buttons_clicked)
        self.radioButton_sp.clicked.connect(self.run_sp_buttons_clicked)
        self.score.setText("0")
        self.callsign.textEdited.connect(self.callsign_changed)
        self.callsign.returnPressed.connect(self.check_esm_with_enter)
        self.callsign.cursorPositionChanged.connect(self.check_esm)
        self.callsign.installEventFilter(self)
        self.wire_fields()

        self.set_rst("59")
        icon_path = fsutils.APP_DATA_PATH
        self.greendot = QtGui.QPixmap(str(icon_path / "greendot.png"))
        self.reddot = QtGui.QPixmap(str(icon_path / "reddot.png"))
        self.redserver = QtGui.QPixmap(str(icon_path / "cloud_red.png"))
        self.greenserver = QtGui.QPixmap(str(icon_path / "cloud_green.png"))
        self.blueserver = QtGui.QPixmap(str(icon_path / "cloud_blue.png"))
        self.greyserver = QtGui.QPixmap(str(icon_path / "cloud_grey.png"))
        self.leftdot.setPixmap(self.greendot)
        self.rightdot.setPixmap(self.reddot)

        self.radio_grey = QtGui.QPixmap(str(icon_path / "radio_grey.png"))
        self.radio_red = QtGui.QPixmap(str(icon_path / "radio_red.png"))
        self.radio_green = QtGui.QPixmap(str(icon_path / "radio_green.png"))
        self.radio_icon.setPixmap(self.radio_grey)

        self.log_it.clicked.connect(self.save_contact)
        self.wipe.clicked.connect(lambda: not1mm.actions.CLEAR_INPUTS(self))
        self.esc_stop.clicked.connect(self.stop_all)
        self.mark.clicked.connect(
            lambda: self.mark_spot(self.current_mode, marked=True)
        )
        self.spot_it.clicked.connect(self.spot_dx)

        for fkey in self.fkey_widgets.values():
            fkey.clicked.connect(self.process_function_key)
            fkey.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
            fkey.customContextMenuRequested.connect(
                lambda _pos, key=fkey: self.macros.edit(key)
            )

        self.cw_band_160.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "160m", "CW"
        )
        self.cw_band_80.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "80m", "CW"
        )
        self.cw_band_60.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "60m", "CW"
        )
        self.cw_band_40.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "40m", "CW"
        )
        self.cw_band_30.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "30m", "CW"
        )
        self.cw_band_20.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "20m", "CW"
        )
        self.cw_band_17.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "17m", "CW"
        )
        self.cw_band_15.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "15m", "CW"
        )
        self.cw_band_12.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "12m", "CW"
        )
        self.cw_band_10.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "10m", "CW"
        )
        self.cw_band_6.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "6m", "CW"
        )
        self.cw_band_4.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "4m", "CW"
        )
        self.cw_band_2.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "2m", "CW"
        )
        self.cw_band_125.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "1.25m", "CW"
        )
        self.cw_band_70cm.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "70cm", "CW"
        )
        self.cw_band_33cm.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "33cm", "CW"
        )
        self.cw_band_23cm.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "23cm", "CW"
        )
        self.cw_band_6cm.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "6cm", "CW"
        )
        self.cw_band_3cm.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "3cm", "CW"
        )

        self.ssb_band_160.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "160m", "SSB"
        )
        self.ssb_band_80.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "80m", "SSB"
        )
        self.ssb_band_60.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "60m", "SSB"
        )
        self.ssb_band_40.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "40m", "SSB"
        )
        self.ssb_band_20.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "20m", "SSB"
        )
        self.ssb_band_17.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "17m", "SSB"
        )
        self.ssb_band_15.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "15m", "SSB"
        )
        self.ssb_band_12.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "12m", "SSB"
        )
        self.ssb_band_10.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "10m", "SSB"
        )
        self.ssb_band_6.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "6m", "SSB"
        )
        self.ssb_band_4.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "4m", "SSB"
        )
        self.ssb_band_2.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "2m", "SSB"
        )
        self.ssb_band_125.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "1.25m", "SSB"
        )
        self.ssb_band_70cm.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "70cm", "SSB"
        )
        self.ssb_band_33cm.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "33cm", "SSB"
        )
        self.ssb_band_23cm.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "23cm", "SSB"
        )
        self.ssb_band_6cm.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "6cm", "SSB"
        )
        self.ssb_band_3cm.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "3cm", "SSB"
        )

        self.rtty_band_160.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "160m", "RTTY"
        )
        self.rtty_band_80.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "80m", "RTTY"
        )
        self.rtty_band_60.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "60m", "RTTY"
        )
        self.rtty_band_40.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "40m", "RTTY"
        )
        self.rtty_band_30.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "30m", "RTTY"
        )
        self.rtty_band_20.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "20m", "RTTY"
        )
        self.rtty_band_17.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "17m", "RTTY"
        )
        self.rtty_band_15.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "15m", "RTTY"
        )
        self.rtty_band_12.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "12m", "RTTY"
        )
        self.rtty_band_10.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "10m", "RTTY"
        )
        self.rtty_band_6.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "6m", "RTTY"
        )
        self.rtty_band_4.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "4m", "RTTY"
        )
        self.rtty_band_2.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "2m", "RTTY"
        )
        self.rtty_band_125.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "1.25m", "RTTY"
        )
        self.rtty_band_70cm.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "70cm", "RTTY"
        )
        self.rtty_band_33cm.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "33cm", "RTTY"
        )
        self.rtty_band_23cm.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "23cm", "RTTY"
        )
        self.rtty_band_6cm.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "6cm", "RTTY"
        )
        self.rtty_band_3cm.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "3cm", "RTTY"
        )
        self.fm_band_160.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "160m", "FM"
        )
        self.fm_band_80.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "80m", "FM"
        )
        self.fm_band_60.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "60m", "FM"
        )
        self.fm_band_40.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "40m", "FM"
        )
        self.fm_band_30.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "30m", "FM"
        )
        self.fm_band_20.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "20m", "FM"
        )
        self.fm_band_17.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "17m", "FM"
        )
        self.fm_band_15.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "15m", "FM"
        )
        self.fm_band_12.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "12m", "FM"
        )
        self.fm_band_10.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "10m", "FM"
        )
        self.fm_band_6.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "6m", "FM"
        )
        self.fm_band_4.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "4m", "FM"
        )
        self.fm_band_2.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "2m", "FM"
        )
        self.fm_band_125.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "1.25m", "FM"
        )
        self.fm_band_70cm.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "70cm", "FM"
        )
        self.fm_band_33cm.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "33cm", "FM"
        )
        self.fm_band_23cm.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "23cm", "FM"
        )
        self.fm_band_6cm.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "6cm", "FM"
        )
        self.fm_band_3cm.mousePressEvent = lambda x: self.change_to_band_and_mode(
            "3cm", "FM"
        )

        self.band_indicators_cw = {
            "160m": self.cw_band_160,
            "80m": self.cw_band_80,
            "60m": self.cw_band_60,
            "40m": self.cw_band_40,
            "30m": self.cw_band_30,
            "20m": self.cw_band_20,
            "17m": self.cw_band_17,
            "15m": self.cw_band_15,
            "12m": self.cw_band_12,
            "10m": self.cw_band_10,
            "6m": self.cw_band_6,
            "4m": self.cw_band_4,
            "2m": self.cw_band_2,
            "1.25m": self.cw_band_125,
            "70cm": self.cw_band_70cm,
            "33cm": self.cw_band_33cm,
            "23cm": self.cw_band_23cm,
            "6cm": self.cw_band_6cm,
            "3cm": self.cw_band_3cm,
        }

        self.band_indicators_ssb = {
            "160m": self.ssb_band_160,
            "80m": self.ssb_band_80,
            "60m": self.ssb_band_60,
            "40m": self.ssb_band_40,
            "20m": self.ssb_band_20,
            "17m": self.ssb_band_17,
            "15m": self.ssb_band_15,
            "12m": self.ssb_band_12,
            "10m": self.ssb_band_10,
            "6m": self.ssb_band_6,
            "4m": self.ssb_band_4,
            "2m": self.ssb_band_2,
            "1.25m": self.ssb_band_125,
            "70cm": self.ssb_band_70cm,
            "33cm": self.ssb_band_33cm,
            "23cm": self.ssb_band_23cm,
            "6cm": self.ssb_band_6cm,
            "3cm": self.ssb_band_3cm,
        }

        self.band_indicators_rtty = {
            "160m": self.rtty_band_160,
            "80m": self.rtty_band_80,
            "60m": self.rtty_band_60,
            "40m": self.rtty_band_40,
            "30m": self.rtty_band_30,
            "20m": self.rtty_band_20,
            "17m": self.rtty_band_17,
            "15m": self.rtty_band_15,
            "12m": self.rtty_band_12,
            "10m": self.rtty_band_10,
            "6m": self.rtty_band_6,
            "4m": self.rtty_band_4,
            "2m": self.rtty_band_2,
            "1.25m": self.rtty_band_125,
            "70cm": self.rtty_band_70cm,
            "33cm": self.rtty_band_33cm,
            "23cm": self.rtty_band_23cm,
            "6cm": self.rtty_band_6cm,
            "3cm": self.rtty_band_3cm,
        }

        self.band_indicators_fm = {
            "160m": self.fm_band_160,
            "80m": self.fm_band_80,
            "60m": self.fm_band_60,
            "40m": self.fm_band_40,
            "30m": self.fm_band_30,
            "20m": self.fm_band_20,
            "17m": self.fm_band_17,
            "15m": self.fm_band_15,
            "12m": self.fm_band_12,
            "10m": self.fm_band_10,
            "6m": self.fm_band_6,
            "4m": self.fm_band_4,
            "2m": self.fm_band_2,
            "1.25m": self.fm_band_125,
            "70cm": self.fm_band_70cm,
            "33cm": self.fm_band_33cm,
            "23cm": self.fm_band_23cm,
            "6cm": self.fm_band_6cm,
            "3cm": self.fm_band_3cm,
        }
        self.all_mode_indicators = {
            "CW": self.band_indicators_cw,
            "SSB": self.band_indicators_ssb,
            "RTTY": self.band_indicators_rtty,
            "FM": self.band_indicators_fm,
        }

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
        # so band_indicators_* dict lookups work.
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
        self.contact = self.database.empty_contact.copy()
        self.previous_contact = (
            self.contact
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

        self.clearinputs()
        self.load_contest()
        self.macros.read()
        self.setup_language_menu()

        self.settings = QSettings("K6GTE", "not1mm")
        if self.settings.value("windowState") is not None:
            self.restoreState(self.settings.value("windowState"))
        if self.settings.value("geometry") is not None:
            self.restoreGeometry(self.settings.value("geometry"))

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
        self.cwspeed_spinbox_changed()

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
                        self.server_icon.setPixmap(self.blueserver)
                    else:
                        self.server_icon.setPixmap(self.greenserver)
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
                        self.current_sn = json_data.get("sn")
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
                        info = getattr(self, "_contact_info", None)
                        if info is not None:
                            self._contact_info = replace(
                                info,
                                is_dupe=bool(json_data.get("isdupe", False)),
                            )
                        self._show_contact_status(getattr(self, "_contact_info", None))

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
            self.contest.process_esm(new_focused_widget=focused_widget)

    def make_button_blue(self, the_button: QtWidgets.QPushButton) -> None:
        """Takes supplied QPushButton object and turns it blue."""
        if the_button is not None:
            the_button.setStyleSheet(
                f"background-color: {catppuccin.BLUE}; color: {catppuccin.BASE};"
            )

    def make_button_green(self, the_button: QtWidgets.QPushButton) -> None:
        """Takes supplied QPushButton object and turns it green."""
        if the_button is not None:
            the_button.setStyleSheet(
                f"background-color: {catppuccin.GREEN}; color: {catppuccin.BASE};"
            )

    def restore_button_color(self, the_button: QtWidgets.QPushButton) -> None:
        """Restores the color of the button"""
        the_button.setStyleSheet("")

    def check_esm_with_enter(self) -> None:
        """Check for ESM, otherwise save contact."""
        if self.use_esm and getattr(self.contest, "UsesESM", False):
            self.contest.process_esm(with_enter=True)
        else:
            self.save_contact()

    def check_esm(self) -> None:
        """Check for ESM."""
        if self.use_esm and getattr(self.contest, "UsesESM", False):
            self.contest.process_esm()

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
                self.check_callsign(self.callsign.text())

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
                self.clearinputs()
                if self.vfo_window:
                    self.vfo_window.msg_from_main(msg)
                vfo = msg.get("freq")
                vfo = float(vfo) * 1000
                if self.rig_control:
                    self.rig_control.set_vfo(int(vfo))
                spot = msg.get("spot", "")
                if spot == "CQ":  # saved CQ frequency, switch to RUN
                    self.clearinputs()
                    self.set_running(True)
                    return
                self.callsign.setText(spot)
                self.callsign_changed()
                self.callsign.setFocus()
                self.callsign.activateWindow()
                self.set_running(False)
                return

            if msg.get("cmd", "") == "SPOTNEAR":
                # Show the spot near the VFO as gray hint, a dupe with "~".
                self.spot_near = msg.get("call", "")
                hint = "~" + self.spot_near if msg.get("dupe") else self.spot_near
                self.callsign.setPlaceholderText(hint)
                return

            if msg.get("cmd", "") == "CHANGECALL":
                self.activateWindow()
                self.callsign.setText(msg.get("call", ""))
                self.callsign.setFocus()
                self.callsign_changed()

            if msg.get("cmd", "") == "CHECKSPOTS" and self.check_window:
                msg["call"] = self.callsign.text()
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
                    box = self.fields.by_column("Name")
                    if box is not None and nickname:
                        box.edit.setText(nickname)
                    elif box is not None and fname:
                        box.edit.setText(fname)
                    elif box is not None and name:
                        box.edit.setText(name)

                if isinstance(grid, str) and len(grid) > 0:
                    self.contact["GridSquare"] = grid
                    if self.station.get("GridSquare", ""):
                        heading = bearing(self.station.get("GridSquare", ""), grid)
                        kilometers = distance(self.station.get("GridSquare", ""), grid)
                        self.heading_distance.setText(
                            f"{grid} Hdg {heading}° LP {reciprocal(heading)}° / "
                            f"distance {int(kilometers * 0.621371)}mi {kilometers}km"
                            f" {msg.get('result', {}).get('name_fmt', '')}"
                        )
                        self.rotator_window.set_requested_azimuth(float(heading))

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
                self.contest.ft8_handler(datadict)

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
            self.radio_icon.setPixmap(displaystate[state])
        except (IndexError, TypeError) as err:
            logger.debug(err)

    def toggle_cw_entry(self) -> None:
        """
        Toggle the CW entry field on and off.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        self.cw_entry_visible = not self.cw_entry_visible
        if self.cw_entry_visible:
            self.last_focus = app.focusWidget()
            self.cw_entry.clear()
            self.cw_entry.show()
            self.cw_entry.setFocus()
            return
        self.cw_entry.hide()
        self.cw_entry.clearFocus()
        if self.last_focus:
            self.last_focus.setFocus()

    def handle_text_change(self) -> None:
        """
        This is called when text is changed in the CW entry field.


        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        newtext = self.cw_entry.text()
        if len(newtext) < len(self.oldtext):
            # self.send_backspace()
            self.oldtext = newtext
            return
        if self._radio_cw_type() == "cat" and self.rig_control is not None:
            self.rig_control.sendcw(newtext[len(self.oldtext) :])
        elif self.cw is not None:
            self.cw.sendcw(newtext[len(self.oldtext) :])
        self.oldtext = newtext

    def change_to_band_and_mode(self, band_name: str, mode: str) -> None:
        """
        Tune to the last frequency used on the chosen band and mode. The
        frequency is read from the "band_memory" preference, which the active
        VFO signals keep up to date for each VFO. If nothing is stored, use
        fakefreq(). Push the frequency to the rig (and bandmap) through
        change_freq() and change_mode().

        Used by the on-screen band buttons (CW/SSB/RTTY x 17 bands). For modes other
        than CW/SSB/RTTY the call is a no-op.

        Parameters
        ----------
        band_name : str
            ADIF band name, e.g. "20m", "70cm". Must be a key of the BANDS table.
        mode : str
            One of "CW", "SSB", "RTTY" (others are silently ignored).

        Returns
        -------
        None
        """

        if mode in ["CW", "SSB", "RTTY", "FM"]:
            freq = fakefreq(band_name, mode)
            # The stored value is in Hz. Use it only if it is in the band.
            stored = str(
                self.get_band_memory(self._active_band_memory_key()).get(
                    f"{band_name}|{mode}", ""
                )
            )
            if stored.isnumeric() and getband(stored) == band_name:
                freq = str(int(stored) / 1000)
            if not freq:
                return
            self.change_freq(freq)
            vfo = float(freq)
            vfo = round(vfo * 1000)
            if mode == "CW":
                mode = self.rig_control.last_cw_mode
            if mode == "RTTY":
                mode = self.rig_control.last_data_mode
            self.change_mode(mode, intended_freq=vfo)

    def _active_vfo(self):
        """The selected radio VFO, or None before discovery."""
        radio = self.__dict__.get("rig_control")
        if radio is None:
            return None
        return getattr(radio, "active_vfo", None)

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
        signature = (cw_type, cw_host, cw_port)
        if signature == self._cw_signature:
            return
        speed = int(self.pref.get("cw_speed", 20))
        if cw_type in ("cwdaemon", "winkeyer", "cat"):
            self.cw = CW(entry, speed)
            cw_speed = getattr(self, "cw_speed", None)
            if cw_speed is not None:
                cw_speed.setValue(speed)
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

    def _install_log_entry_context_menu(self) -> None:
        widgets = [
            self,
            getattr(self, "centralwidget", None),
            getattr(self, "callsign", None),
            *self.extra_edits(),
        ]
        for widget in widgets:
            if widget is None:
                continue
            widget.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
            try:
                widget.customContextMenuRequested.disconnect(
                    self._log_entry_context_menu_requested
                )
            except (TypeError, RuntimeError):
                ...
            widget.customContextMenuRequested.connect(
                self._log_entry_context_menu_requested
            )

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
        timer = getattr(self, "radio_housekeeping_timer", None)
        if timer is not None:
            timer.stop()

        if self.tray_icon is not None:
            self.tray_icon.hide()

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

        self.system_message.setText(message)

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

        self.configuration_dialog = Settings(fsutils.APP_DATA_PATH, self.pref)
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
            self.contact = self.database.empty_contact.copy()
            self.previous_contact = self.contact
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

            self.clearinputs()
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
            self.contact = self.database.empty_contact.copy()
            self.previous_contact = self.contact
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

            self.clearinputs()
            self.open_contest()

    def new_contest(self) -> None:
        """Create new contest in existing database."""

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
                        self.fields.apply_upper()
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
                        self.contest.init_contest()
                        self.warn_about_udc_limits()
                        self.hide_band_mode(
                            self.contest_settings.get("ModeCategory", "")
                        )
                        logger.debug("%s", f"{self.contest_settings}")
                        if self.contest_settings.get("ModeCategory", "") == "CW":
                            self.setmode("CW")
                            self.radio_state["mode"] = "CW"
                            if self.rig_control and self.rig_control.online:
                                self.rig_control.set_mode("CW")
                            band = getband(str(self.radio_state.get("vfoa", "0.0")))
                            self.set_band_indicator(band)
                            self.set_window_title()
                        if self.contest_settings.get("ModeCategory", "") == "RTTY":
                            self.setmode("RTTY")
                            self.radio_state["mode"] = "RTTY"
                            if self.rig_control and self.rig_control.online:
                                self.rig_control.set_mode("RTTY")
                            band = getband(str(self.radio_state.get("vfoa", "0.0")))
                            self.set_band_indicator(band)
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
                            self.set_band_indicator(band)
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
                    if self.contest.mode in ["CW", "BOTH"]:
                        self.cw_speed.show()
                    else:
                        self.cw_speed.hide()

                if self.contest.SupportsFT8:
                    self.contest.set_self()
                    self.ft8.set_callback(self.contest.ft8_handler)
                else:
                    self.ft8.set_callback(None)

                self.clearinputs()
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
                    # bytesToSend = bytes(dumps(self.contact), encoding="ascii")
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

                self.system_message.setText(f"{self.contest.name} loaded. Good DX!")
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

    def hide_band_mode(self, the_mode: str) -> None:
        """
        Hide the unused band and mode frames.
        Show the used band and mode frames.

        Parameters
        ----------
        the_mode : str
        The mode to show.

        Returns
        -------
        None
        """

        logger.debug("%s", f"{the_mode}")
        self.Band_Mode_Frame_CW.hide()
        self.Band_Mode_Frame_SSB.hide()
        self.Band_Mode_Frame_RTTY.hide()
        self.Band_Mode_Frame_FM.hide()
        modes = {
            "CW": (self.Band_Mode_Frame_CW,),
            "SSB": (self.Band_Mode_Frame_SSB,),
            "PHONE": (self.Band_Mode_Frame_SSB,),
            "RTTY": (self.Band_Mode_Frame_RTTY,),
            "PSK": (self.Band_Mode_Frame_RTTY,),
            "SSB+CW": (self.Band_Mode_Frame_CW, self.Band_Mode_Frame_SSB),
            "SSB+CW+FM": (
                self.Band_Mode_Frame_CW,
                self.Band_Mode_Frame_SSB,
                self.Band_Mode_Frame_FM,
            ),
            "BOTH": (self.Band_Mode_Frame_CW, self.Band_Mode_Frame_SSB),
            "MIXED": (self.Band_Mode_Frame_CW, self.Band_Mode_Frame_SSB),
            "DIGITAL": (self.Band_Mode_Frame_RTTY,),
            "SSB+CW+DIGITAL": (
                self.Band_Mode_Frame_RTTY,
                self.Band_Mode_Frame_CW,
                self.Band_Mode_Frame_SSB,
            ),
            "FM": (self.Band_Mode_Frame_FM,),
        }
        frames = modes.get(the_mode)
        if frames:
            for frame in frames:
                frame.show()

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
        self.clearinputs()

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

    def clear_band_indicators(self) -> None:
        """
        Clear the indicators.

        Parameters:
        ----------
        None

        Returns:
        -------
        None
        """
        for indicators in self.all_mode_indicators.values():
            for indicator in indicators.values():
                indicator.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
                indicator.setStyleSheet(f"color: {self.text_color.name()};")

    def mark_multiplier_windows_dirty(self) -> None:
        """Let the multiplier windows pick up a band change on their timer."""
        for name in ("dxcc_window", "zone_window", "multiplier_window"):
            window = getattr(self, name, None)
            if window is not None:
                window.mark_dirty()

    def set_band_indicator(self, band: str) -> None:
        """
        Set the band indicator

        Parameters:
        ----------
        band: str
        band to set indicator for

        Returns:
        -------
        None
        """

        if band and self.current_mode:
            self.clear_band_indicators()
            indicator = self.all_mode_indicators[self.current_mode].get(band, None)
            if indicator:
                indicator.setFrameShape(QtWidgets.QFrame.Shape.Box)
                indicator.setStyleSheet("color: rgb(127,127,0);")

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
            self.contest.init_contest()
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

    def cwspeed_spinbox_changed(self) -> None:
        """
        Triggered when value of CW speed in the spinbox changes.

        Parameters:
        ----------
        None

        Returns:
        -------
        None
        """
        self.pref["cw_speed"] = self.cw_speed.value()
        if self.cw is None:
            return
        self.cw.speed = self.cw_speed.value()
        if self.cw.servertype == 1:
            self.cw.sendcw(f"\x1b2{self.cw.speed}")
        if self.cw.servertype == 2:
            self.cw.set_winkeyer_speed(self.cw.speed)
        if self.rig_control and self._radio_cw_type() == "cat":
            self.rig_control.set_cw_speed(self.cw.speed)

    def stop_cw(self) -> None:
        """Stops CW output"""
        self.auto_cq = False
        self.leftdot.hide()
        self.cwprogressBar.hide()
        if self.cw is not None:
            if self.cw.servertype == 1:
                self.cw.sendcw("\x1b4")
                return
            if self.cw.servertype == 2:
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
        dx = self.callsign.text()
        if freq and dx:
            self.spots.mark(dx, float(int(freq) / 1000), comment, marked=marked)

    def spot_dx(self) -> None:
        """Build a SPOTDX command and send it to the cluster window."""
        if self.cluster_window:
            freq = self.radio_state.get("vfoa")
            dx = self.callsign.text()
            if freq and dx:
                cmd = {"cmd": "SPOTDX", "callsign": dx, "freq": float(int(freq) / 1000)}
            elif self.previous_contact["Call"] and self.previous_contact["Freq"]:
                cmd = {
                    "cmd": "SPOTDX",
                    "callsign": self.previous_contact["Call"],
                    "freq": self.previous_contact["Freq"],
                }
            else:
                cmd = None
            if cmd:
                self.cluster_window.msg_from_main(cmd)

    def get_sn(self) -> None:
        """Generate a serial number."""
        # {
        #     "cmd": "GET_SN",
        #     "Operator": "K6GTE",
        #     "NetBiosName": "fredo",
        # }
        if (
            self.pref.get("useserver", False) is True
            and self.contest_settings.get("OperatorCategory", "") in ("MULTI-OP")
            and self.contest_settings.get("TransmitterCategory", "")
            not in ("ONE", "SWL")
        ):
            if self.current_sn is None:
                self.current_sn = "REQUESTED"
                cmd = {}
                cmd["cmd"] = "GET_SN"
                cmd["Operator"] = self.pref.get("current_op", "")
                cmd["NetBiosName"] = socket.gethostname()
                try:
                    self.server_channel.send_as_json(cmd)
                except OSError as err:
                    logger.warning("%s", err)
        else:
            result = self.database.get_serial()
            self.current_sn = str(result.get("serial_nr", "1"))
            if self.current_sn == "None":
                self.current_sn = "1"

    def process_key_bindings(self, event: QKeyEvent, obj=None) -> bool:
        """
        Common key intercept code for eventFilter and keyPressEvent.
        """
        if event.key() == Qt.Key.Key_Space:
            return self.space_in_entry(obj)

        key_bindings = self.pref.get(
            "key_bindings", not1mm.actions.default_key_bindings
        )
        key_name = QKeySequence(event.key() | event.modifiers().value).toString()

        action = None
        for context in binding_contexts(self.fields, self.callsign, self.cw_entry, obj):
            action = key_bindings.get(f"{context}:{key_name}", None)
            if action:
                break
        # generic binding
        if action is None:
            action = key_bindings.get(key_name, None)

        if action:
            if action_function := getattr(not1mm.actions, action, None):
                action_function(self)
                return True
        return False  # key not handled here

    # SPACE walks to the next field the same way TAB does, except in a box the
    # contest lists in SpaceKeepsFocus or whose FieldSpec says a space is data
    # (a name, a grid, "Name 1010# SPC").  In the callsign it ends the call and
    # runs what was typed -- a command or a frequency.
    def space_in_entry(self, obj) -> bool:
        """Handle a SPACE typed in an entry field.

        True when the key was consumed: it stepped out of the field, or, in
        the callsign, ended the call.  False leaves the space to the widget.
        """
        if obj is None:
            obj = self.focusWidget()
        if obj == self.callsign:
            self.callsign_command()
            return True
        field = self.fields.field_for_edit(obj)
        if field is None:
            return False
        keeps = getattr(self.contest, "SpaceKeepsFocus", ())
        if field.name in keeps or not field.spec.space_advances:
            return False
        next_tab = self.tab_next.get(obj) or self.fields.last_edit()
        next_tab.setFocus()
        next_tab.deselect()
        next_tab.end(False)
        return True

    def eventFilter(self, obj, event) -> bool:
        """
        This intercepts key events on the input widgets.
        True: event processing stops here.
        False: further processing in the input widget (bindings like Ctrl+A),
        then forwarded to MainWindow.keyPressEvent.
        """

        if event.type() == QEvent.Type.FocusIn:
            self.entry_focus_in(obj, event)
            return False
        if event.type() == QEvent.Type.FocusOut:
            self.entry_focus_out(obj)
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
                self.set_running(True)
                # self.make_button_blue(self.F1)
                self.leftdot.show()
                self.cwprogressBar.setValue(100)
                self.cwprogressBar.show()
                self.auto_cq = True
                self.auto_cq_then = datetime.datetime.now(tz=datetime.UTC)
                self.auto_cq_time = datetime.datetime.now(
                    tz=datetime.UTC
                ) + datetime.timedelta(milliseconds=self.auto_cq_delay)
            self.process_function_key(self.F1)
            return
        if event.key() == Qt.Key.Key_F2:
            self.process_function_key(self.F2)
            return
        if event.key() == Qt.Key.Key_F3:
            self.process_function_key(self.F3)
            return
        if event.key() == Qt.Key.Key_F4:
            self.process_function_key(self.F4)
            return
        if event.key() == Qt.Key.Key_F5:
            self.process_function_key(self.F5)
            return
        if event.key() == Qt.Key.Key_F6:
            self.process_function_key(self.F6)
            return
        if event.key() == Qt.Key.Key_F7:
            self.process_function_key(self.F7)
            return
        if event.key() == Qt.Key.Key_F8:
            self.process_function_key(self.F8)
            return
        if event.key() == Qt.Key.Key_F9:
            self.process_function_key(self.F9)
            return
        if event.key() == Qt.Key.Key_F10:
            self.process_function_key(self.F10)
            return
        if event.key() == Qt.Key.Key_F11:
            self.process_function_key(self.F11)
            return
        if event.key() == Qt.Key.Key_F12:
            self.process_function_key(self.F12)

    def wire_fields(self) -> None:
        """Connect the current exchange boxes to the window's handlers.

        Called once at startup and again after a contest load replaces the
        boxes; the old widgets (and their connections) are gone by then.
        """
        for field in self.fields:
            edit = field.edit
            edit.returnPressed.connect(self.check_esm_with_enter)
            edit.cursorPositionChanged.connect(self.check_esm)
            edit.textEdited.connect(self.entry_field_changed)
            edit.installEventFilter(self)
        self._install_log_entry_context_menu()

    def _sync_callsign_widgets(self) -> None:
        """Point the window and the .ui form at the callsign Fields built.

        load_ui() keeps the generated form so retranslateUi() can re-apply the
        language; its callsign entries still reference the deleted placeholder,
        so they have to be replaced or a language switch would touch dead
        objects.
        """
        self.CallSignTextFrame = self.fields.callsign_frame
        self.CallSignTextLabel = self.fields.callsign_label
        self.CallSignText = self.fields.callsign
        ui = getattr(self, "_ui", None)
        if ui is not None:
            ui.CallSignTextFrame = self.CallSignTextFrame
            ui.CallSignTextLabel = self.CallSignTextLabel
            ui.CallSignText = self.CallSignText

    def after_fields_rebuilt(self) -> None:
        """Finish a rebuild: rewire, and re-apply what lives outside the row."""
        self._sync_callsign_widgets()
        self.wire_fields()
        # The widget the ESM state machine last saw has just been deleted.
        self.current_widget_object = None
        # Refocus to input field for ESM.
        self.current_widget_object = QApplication.instance().focusObject()
        if self.current_palette is not None:
            self.fields.apply_palette(self.current_palette)

    def set_rst(self, text: str) -> None:
        """Put *text* in each report box this contest actually shows."""
        for edit in self.fields.report_edits():
            edit.setText(text)

    def entry_focus_in(self, obj, event) -> None:
        """Settle an entry field the operator has just TABbed into.

        QLineEdit selects the whole text when it takes focus with TAB, and it
        does that after this filter has run, so the fix is deferred: the entry
        window wants the cursor at the end instead -- or, for an RST field,
        the middle digit of a "599" -- see settle_tab_focus().
        """
        if event.reason() in (
            Qt.FocusReason.TabFocusReason,
            Qt.FocusReason.BacktabFocusReason,
        ):
            QtCore.QTimer.singleShot(0, lambda: self.settle_tab_focus(obj))

    def settle_tab_focus(self, obj) -> None:
        """Put the cursor at the end of the field TAB has just moved into."""
        obj.deselect()
        obj.end(False)
        if obj in self.fields.report_edits():
            self.highlight_599(obj)

    def highlight_599(self, field: QLineEdit) -> None:
        if field.text() == "599" and self.pref.get("edit_rst", False):
            field.setSelection(1, 1)

    def _reapply_prefill(self) -> None:
        """Refill emptied boxes from the current call's prefill."""
        prefill, mismatched = getattr(self, "_entry_prefill", ({}, frozenset()))
        if not prefill:
            return
        self.fields.apply_prefill(prefill, mismatched)
        self._refresh_live_contact_status()

    def entry_focus_out(self, obj) -> None:
        """Commit the callsign and re-offer prefill after leaving a field."""
        if obj == self.callsign:
            self._reapply_prefill()
            self.callsign_commit()
        elif self.fields.field_for_edit(obj) is not None:
            self._reapply_prefill()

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
        """Show radio name, VFO label, frequency in kHz and mode."""
        label = getattr(self, "vfo_label", None)
        if label is None:
            return
        if vfo is None or vfo.freq <= 0:
            label.setText("")
            return
        parts = [
            self._radio_display_name(),
            str(vfo.label),
            f"{vfo.freq / 1000:.1f}",
        ]
        if vfo.mode:
            parts.append(str(vfo.mode))
        label.setText(" · ".join(parts))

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

    def clearinputs(self) -> None:
        """
        Clears the text input fields and sets focus to callsign field.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        self.contact = self.database.empty_contact.copy()
        self._contact_info = None
        self._entry_prefill = ({}, frozenset())
        self._show_contact_status(None)
        self.heading_distance.setText("")
        self.history_info.setText("")
        self.dx_entity.setText("")

        if self.contest:
            mults = self.contest.show_mults()
            qsos = self.contest.show_qso()
            score = self.contest.calc_score()
            self.score.setText(f"{qsos} QSO, {mults} mult, score: {score}")
            if self.n1mm and self.n1mm.send_score_packets:
                self.n1mm.score_report["score"] = score
                self.n1mm.score_report["timestamp"] = datetime.datetime.now(
                    datetime.UTC
                ).isoformat(" ")[:19]
                self.n1mm.score_report["contest"] = self.contest.cabrillo_name
                self.n1mm.score_report["call"] = self.station.get("Call", "")
                self.n1mm.score_report["ops"] = self.pref.get("current_op", "")
                self.n1mm.score_report["class"] = {
                    "ops": self.contest_settings.get("OperatorCategory", ""),
                    "mode": self.contest_settings.get("ModeCategory", ""),
                    "power": self.contest_settings.get("PowerCategory", ""),
                    "bands": self.contest_settings.get("BandCategory", ""),
                    "transmitter": self.contest_settings.get("TransmitterCategory", ""),
                }
                self.update_n1mm_score()

            self.contest.reset_label()
            if not self.contest.name in (
                "ICWC Medium Speed Test",
                "RAEM",
                "QSO PARTY SN",
                "California QSO Party",
            ):
                match self.current_mode:
                    case "LSB" | "USB" | "SSB" | "FM" | "AM":
                        self.set_rst("59")
                    case "CW" | "CW-U" | "CW-L" | "CW-R" | "CWR":
                        self.set_rst("599")
                    case (
                        "FT8"
                        | "FT4"
                        | "RTTY"
                        | "PSK31"
                        | "FSK441"
                        | "MSK144"
                        | "JT65"
                        | "JT9"
                        | "Q65"
                        | "PKTUSB"
                        | "PKTLSB"
                    ):
                        self.set_rst("599")
                    case _:
                        self.set_rst("")
                # end match
            else:
                self.set_rst("")
        self.callsign.clear()
        self.fields.clear_exchange()
        self.callsign.setFocus()
        cmd = {}
        cmd["cmd"] = "CALLCHANGED"
        cmd["call"] = ""
        if self.log_window:
            self.log_window.msg_from_main(cmd)
        if self.bandmap_window:
            self.bandmap_window.msg_from_main(cmd)
        if self.check_window:
            self.check_window.msg_from_main(cmd)

    def save_contact(self) -> None:
        """
        Save contact to database.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """

        logger.debug("saving contact")
        if self.contest is None:
            self.show_message_box("You have no contest defined...")
            return
        if len(self.callsign.text()) < 3:
            return
        if not any(char.isdigit() for char in self.callsign.text()):
            return
        if not any(char.isalpha() for char in self.callsign.text()):
            return
        self.contact["TS"] = datetime.datetime.now(datetime.UTC).isoformat(" ")[:19]
        self.contact["Call"] = self.callsign.text()
        mode = normalize_mode(self.contact.get("Mode", ""))
        if mode not in ("FT8", "FT4", "PSK", "RTTY", "DIGI"):
            self.contact["Freq"] = round(
                float(self.radio_state.get("vfoa", 0.0)) / 1000, 2
            )
            self.contact["QSXFreq"] = round(
                float(self.radio_state.get("vfoa", 0.0)) / 1000, 2
            )
            mode = normalize_mode(self.radio_state.get("mode", ""))
        self.contact["Mode"] = mode
        self.contact["Freq"] = round(float(self.radio_state.get("vfoa", 0.0)) / 1000, 2)
        self.contact["QSXFreq"] = round(
            float(self.radio_state.get("vfoa", 0.0)) / 1000, 2
        )
        # DXLOG.ContestName is the Cabrillo name; ContestInstance.ContestName
        # is the contest's basename (see not1mm.lib.contest.ContestBase).
        self.contact["ContestName"] = self.contest.cabrillo_name
        self.contact["ContestNR"] = self.pref.get("contest", "0")
        self.contact["StationPrefix"] = self.station.get("Call", "")
        self.contact["WPXPrefix"] = calculate_wpx_prefix(self.callsign.text())
        self.contact["IsRunQSO"] = self.radioButton_run.isChecked()
        self.contact["Operator"] = self.pref.get("current_op", "")

        if self.RoverLocation:
            self.contact["RoverLocation"] = self.RoverLocation
        else:
            self.contact["RoverLocation"] = self.station.get("RoverQTH", "").upper()

        self.contact["NetBiosName"] = socket.gethostname()
        self.contact["IsOriginal"] = 1
        self.contact["ID"] = uuid.uuid4().hex
        self.contact["Mode"] = normalize_mode(self.contact.get("Mode", ""))
        contact_info.fill_country_facts(
            self,
            self.contact["Call"],
            self.contact,
            self.contest.ZoneType,
        )
        self.contest.set_contact_vars(self.contact, self.fields)
        self.contest.fill_fixed_sent_exchange(self.contact, self.fields)
        self.contest.prepare_contact(self.contact)
        self.contest.before_log_contact(self.contact)
        info = contact_info.build(
            self,
            self.contest,
            self.contact["Call"],
            contact=self.contact,
        )
        self.contest.mark_multipliers(self.contact, info)
        debug_output = f"{self.contact}"
        logger.debug(debug_output)

        if self.n1mm:
            logger.debug("packets %s", f"{self.n1mm.send_contact_packets}")
            if self.n1mm.send_contact_packets:
                self.n1mm.contact_info["timestamp"] = self.contact["TS"]
                self.n1mm.score_report["timestamp"] = self.contact["TS"]
                self.n1mm.contact_info["oldcall"] = self.n1mm.contact_info["call"] = (
                    self.contact["Call"]
                )
                self.n1mm.contact_info["txfreq"] = self.n1mm.contact_info["rxfreq"] = (
                    self.n1mm.radio_info["Freq"]
                )
                self.n1mm.contact_info["mode"] = adif_mode_pair(self.contact["Mode"])[0]
                self.n1mm.contact_info["contestname"] = self.contact[
                    "ContestName"
                ].replace("-", "")
                self.n1mm.score_report["contest"] = self.contact["ContestName"].replace(
                    "-", ""
                )
                self.n1mm.contact_info["contestnr"] = self.contact["ContestNR"]
                self.n1mm.contact_info["stationprefix"] = self.contact["StationPrefix"]
                self.n1mm.contact_info["wpxprefix"] = self.contact["WPXPrefix"]
                self.n1mm.contact_info["continent"] = self.contact.get("Continent", "")
                self.n1mm.contact_info["countryprefix"] = self.contact.get(
                    "CountryPrefix", ""
                )
                self.n1mm.contact_info["IsRunQSO"] = self.contact["IsRunQSO"]
                self.n1mm.contact_info["operator"] = self.contact["Operator"]
                self.n1mm.score_report["call"] = self.contact["Operator"]
                self.n1mm.contact_info["mycall"] = self.contact["Operator"]
                self.n1mm.contact_info["StationName"] = self.n1mm.contact_info[
                    "NetBiosName"
                ] = self.contact["NetBiosName"]
                self.n1mm.contact_info["IsOriginal"] = self.contact["IsOriginal"]
                self.n1mm.contact_info["ID"] = self.contact["ID"]
                self.n1mm.contact_info["points"] = self.contact["Points"]
                self.n1mm.contact_info["snt"] = self.contact["SNT"]
                self.n1mm.contact_info["rcv"] = self.contact["RCV"]
                self.n1mm.contact_info["sntnr"] = self.contact["SentNr"]
                self.n1mm.contact_info["rcvnr"] = self.contact["NR"]
                self.n1mm.contact_info["ismultiplier1"] = self.contact.get(
                    "IsMultiplier1", 0
                )
                self.n1mm.contact_info["ismultiplier2"] = self.contact.get(
                    "IsMultiplier2", 0
                )
                self.n1mm.contact_info["ismultiplier3"] = self.contact.get(
                    "IsMultiplier3", 0
                )
                self.n1mm.contact_info["section"] = self.contact["Sect"]
                self.n1mm.contact_info["prec"] = self.contact["Prec"]
                self.n1mm.contact_info["ck"] = self.contact["CK"]
                self.n1mm.contact_info["zone"] = self.contact["ZN"]
                self.n1mm.contact_info["power"] = self.contact["Power"]
                if float(self.contact["Band"]) <= 3.5:
                    self.n1mm.contact_info["band"] = self.contact["Band"]
                else:
                    self.n1mm.contact_info["band"] = str(
                        int(float(self.contact["Band"]))
                    )
                logger.debug("%s", f"{self.n1mm.contact_info}")
                self.n1mm.send_contact_info()

        self.database.log_contact(self.contact)
        self.contest.after_log_contact(self.contact)
        self.spots.contact_logged(self.contest, self.contact)
        if not self.pref["run_state"]:  # in S&P mode, put the contact into the bandmap
            self.mark_spot(comment=self.current_mode)

        # Copy the last contact so it can be sent to the cluster:
        self.previous_contact = dict(self.contact)
        self.current_sn = None
        # server
        if self.pref.get("useserver", False) is True:
            stale = datetime.datetime.now(tz=datetime.UTC) + datetime.timedelta(
                seconds=30
            )
            self.contact["cmd"] = "POST"
            self.contact["expire"] = stale.isoformat()
            self.server_commands.append(self.contact)
            try:
                self.server_channel.send_as_json(self.contact)
            except OSError as err:
                logger.warning("%s", err)
        self.clearinputs()
        self.update_rtc_xml()
        cmd = {}
        cmd["cmd"] = "UPDATELOG"
        if self.log_window:
            self.log_window.msg_from_main(cmd)
        if self.check_window:
            self.check_window.msg_from_main(cmd)
        if self.statistics_window:
            self.statistics_window.msg_from_main(cmd)
        if self.dxcc_window:
            self.dxcc_window.msg_from_main(cmd)
        if self.zone_window:
            self.zone_window.msg_from_main(cmd)
        if self.multiplier_window:
            self.multiplier_window.msg_from_main(cmd)
        if self.rate_window:
            self.rate_window.msg_from_main(cmd)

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

        self.settings_dialog = EditStation(fsutils.APP_DATA_PATH)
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

    def process_macro(self, macro: str, cut: bool = True) -> str:
        """
        Process CW macro substitutions for contest.

        Parameters
        ----------
        macro : str
        Macro to process.
        cut : bool
        Whether the serial and the RST get CW cut numbers, which is only what
        goes over the air.  ``cut=False`` is the logged form, for the contest
        prefill: the serial stays digits.

        Returns
        -------
        str
        Processed macro.
        """

        if self.current_sn is not None:
            next_serial = str(self.current_sn)
        else:
            next_serial = ""

        result = self.database.get_last_serial()
        prev_serial = str(result.get("serial_nr", "1")).zfill(3)
        macro = macro.upper()
        macro = macro.replace(  # handle EXCH first so it can contain more macros
            "{EXCH}", self.contest_settings.get("SentExchange", "xxx")
        )
        # UDC spells the serial marker "001"; accept it as "#".
        if macro.split(" ", 1)[0] == "001":
            macro = macro.replace("001", "#", 1)
        macro = macro.replace("#", self.format_serial(next_serial, cut))
        macro = macro.replace("{MYCALL}", self.station.get("Call", ""))
        macro = macro.replace("{MYGRID}", self.station.get("GridSquare", ""))
        macro = macro.replace("{HISCALL}", self.callsign.text())
        # Per-box placeholders, named after the field.  {SNT} and {SENTNR}
        # keep their RST/serial formatting below; these are the raw text.
        for box_name, token in (
            ("RCVText", "{RCV}"),
            ("RcvNrText", "{RCVNR}"),
            ("Exchange1Text", "{EXCHANGE1}"),
            ("MiscText", "{MISC}"),
            ("SectText", "{SECT}"),
            ("GridSquareText", "{GRID}"),
            ("NameText", "{NAME}"),
            ("CommentText", "{COMMENT}"),
        ):
            edit = self.fields.edit(box_name)
            if edit is not None and token in macro:
                macro = macro.replace(token, edit.text())
        # {OTHER1}/{OTHER2} are the first/second box after the reports;
        # {SENTNR} follows the box that carries SentNr, wherever the contest
        # put it (the first extra box when it has no dedicated one).
        extras = self.extra_edits()
        other1 = extras[0].text() if extras else ""
        other2 = extras[1].text() if len(extras) > 1 else ""
        macro = macro.replace("{OTHER1}", other1)
        macro = macro.replace("{OTHER2}", other2)
        snt = self.fields.edit("SNTText")
        macro = macro.replace(
            "{SNT}", self.format_rst(snt.text() if snt is not None else "", cut)
        )
        sent_nr = self.fields.by_column("SentNr")
        sent_nr_text = sent_nr.edit.text() if sent_nr is not None else other1
        macro = macro.replace("{SENTNR}", self.format_serial(sent_nr_text, cut))
        macro = macro.replace("{PREVNR}", self.format_serial(str(prev_serial), cut))
        macro = macro.replace("{PREVCALL}", self.previous_contact.get("Call", ""))

        if "{TX}" in macro:
            macro = macro.replace("{TX}", "")
            self.ptt_on()
        if "{RX}" in macro:
            macro = macro.replace("{RX}", "")
            self.ptt_off()
        if "{TX/RX}" in macro:
            macro = macro.replace("{TX/RX}", "")
            if self.rig_control:
                ptt_state = self.rig_control.get_ptt()
                logger.debug(f"PTT State: {ptt_state} (type={type(ptt_state)})")
                if str(ptt_state) == "0":
                    self.ptt_on()
                else:
                    self.ptt_off()
        if "{LOGIT}" in macro:
            macro = macro.replace("{LOGIT}", "")
            self.save_contact()
        if "{MARK}" in macro:
            macro = macro.replace("{MARK}", "")
            self.mark_spot(comment=self.current_mode, marked=True)
        if "{SPOT}" in macro:
            macro = macro.replace("{SPOT}", "")
            self.spot_dx()
        if "{RUN}" in macro:
            macro = macro.replace("{RUN}", "")
            self.set_running(True)
        if "{SANDP}" in macro:
            macro = macro.replace("{SANDP}", "")
            self.set_running(False)
        if "{WIPE}" in macro:
            macro = macro.replace("{WIPE}", "")
            self.clearinputs()
        if "{VOICE0}" in macro:
            macro = macro.replace("{VOICE0}", "")
            if self.rig_control:
                self.rig_control.sendvoicememory(memoryspot=0)
        if "{VOICE1}" in macro:
            macro = macro.replace("{VOICE1}", "")
            if self.rig_control:
                self.rig_control.sendvoicememory(memoryspot=1)
        if "{VOICE2}" in macro:
            macro = macro.replace("{VOICE2}", "")
            if self.rig_control:
                self.rig_control.sendvoicememory(memoryspot=2)
        if "{VOICE3}" in macro:
            macro = macro.replace("{VOICE3}", "")
            if self.rig_control:
                self.rig_control.sendvoicememory(memoryspot=3)
        if "{VOICE4}" in macro:
            macro = macro.replace("{VOICE4}", "")
            if self.rig_control:
                self.rig_control.sendvoicememory(memoryspot=4)
        if "{VOICE5}" in macro:
            macro = macro.replace("{VOICE5}", "")
            if self.rig_control:
                self.rig_control.sendvoicememory(memoryspot=5)
        if "{VOICE6}" in macro:
            macro = macro.replace("{VOICE6}", "")
            if self.rig_control:
                self.rig_control.sendvoicememory(memoryspot=6)
        if "{VOICE7}" in macro:
            macro = macro.replace("{VOICE7}", "")
            if self.rig_control:
                self.rig_control.sendvoicememory(memoryspot=7)
        if "{VOICE8}" in macro:
            macro = macro.replace("{VOICE8}", "")
            if self.rig_control:
                self.rig_control.sendvoicememory(memoryspot=8)
        if "{VOICE9}" in macro:
            macro = macro.replace("{VOICE9}", "")
            if self.rig_control:
                self.rig_control.sendvoicememory(memoryspot=9)
        if "{VOICE10}" in macro:
            macro = macro.replace("{VOICE10}", "")
            if self.rig_control:
                self.rig_control.sendvoicememory(memoryspot=10)
        return macro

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
            # self.leftdot.setPixmap(self.greendot)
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
            # self.leftdot.setPixmap(self.reddot)
            # app.processEvents()
            self.rig_control.ptt_off()

    @pyqtSlot()
    def process_function_key(
        self, function_key: QPushButton = None, rttysendrx: bool = True
    ) -> None:
        """
        Called when a function key is clicked. This is marked @pyqtSlot() so
        when invoked via `fkey.clicked.connect(self.process_function_key)`, it
        does *not* get "clicked" passed and function_key=None doesn't get
        overwritten.

        Parameters
        ----------
        function_key : QPushButton
        Function key to process.
        When None, the originating button is determined by self.sender().

        rttysendrx : bool
        Should a '^r' be appended.

        Returns
        -------
        None
        """

        if function_key is None:
            function_key = self.sender()

        logger.debug("Function Key: %s", function_key.text())
        if function_key is self.F1 and self.pref["run_state"]:
            self.mark_cq()
        if self._is_phone_mode():
            self.voice_output_available = has_output_device(self._radio_sound_output())
            if not self.voice_output_available:
                self.show_CW_macros()
                logger.warning("No available output sound device for voice keying.")
                return
        if function_key.toolTip()[0:3] == "RI:":
            self.rig_control.send_cat_string(function_key.toolTip()[3:])
            return
        if self.n1mm:
            self.n1mm.radio_info["FunctionKeyCaption"] = function_key.text()
        if self._is_phone_mode():
            self.voice_process.voice_string(self.process_macro(function_key.toolTip()))
            return
        if self.radio_state.get("mode") in [
            "RTTY",
            "USB-D",
            "LSB-D",
            "PKTLSB",
            "PKTUSB",
            "DIGI-U",
            "DIGI-L",
        ]:
            self.fldigi_util.send_string(
                self.process_macro(function_key.toolTip()), rxafter=rttysendrx
            )
            return
        if self.cw:
            macro_contests = self.process_macro(function_key.toolTip())
            if macro_contests == "":
                return
            if self._radio_cw_type() == "cat" and self.rig_control is not None:
                self.rig_control.sendcw(macro_contests + " ")
                return
            self.cw.sendcw(macro_contests + " ")
            if self._radio_cw_type() == "winkeyer":
                # I put this back in 'cause no one will know to update winkeyerserial.
                time.sleep(0.2)

    def set_running(self, run: bool) -> None:
        """Set Run/S&P. Avoid re-reading all state when nothing changed."""
        if run != self.pref["run_state"]:
            if run:
                self.radioButton_run.setChecked(True)
            else:
                self.radioButton_sp.setChecked(True)
            self.run_sp_buttons_clicked()

    def toggle_run_sp(self) -> None:
        """Toggles the radioButton_run and radioButton_sp."""
        self.set_running(not self.pref["run_state"])

    def run_sp_buttons_clicked(self) -> None:
        """
        Handle Run/S&P mode changes.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """
        self.pref["run_state"] = self.radioButton_run.isChecked()
        Preferences.save()
        self.macros.read()
        self.check_esm()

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

        if self.pref.get("run_state", False) is True:
            self.radioButton_run.setChecked(True)
        else:
            self.radioButton_sp.setChecked(True)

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

        try:
            self.auto_cq_delay = int(self.pref.get("auto_cq_interval", 15)) * 1000
        except ValueError:
            self.auto_cq_delay = 15000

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

        self.show_command_buttons()
        self.show_CW_macros()

        # If bands list is empty fill it with HF.
        if self.pref.get("bands", []) == []:
            self.pref["bands"] = [
                "160m",
                "80m",
                "40m",
                "20m",
                "15m",
                "10m",
            ]

        # Hide all the bands and then show only the wanted bands.
        for _indicator in [
            self.band_indicators_cw,
            self.band_indicators_ssb,
            self.band_indicators_rtty,
            self.band_indicators_fm,
        ]:
            for _bandind in _indicator.values():
                _bandind.hide()
            for band_to_show in self.pref.get("bands", []):
                if band_to_show in _indicator:
                    _indicator[band_to_show].show()

        self.use_call_history = self.pref.get("use_call_history", False)
        if self.use_call_history:
            self.history_info.show()
        else:
            self.history_info.hide()
        self.use_esm = self.pref.get("use_esm", False)
        self.esm_dict["CQ"] = self.fkey_widgets.get(
            self.pref.get("esm_cq", "DISABLED"), None
        )
        self.esm_dict["EXCH"] = self.fkey_widgets.get(
            self.pref.get("esm_exch", "DISABLED"), None
        )
        self.esm_dict["QRZ"] = self.fkey_widgets.get(
            self.pref.get("esm_qrz", "DISABLED"), None
        )
        self.esm_dict["AGN"] = self.fkey_widgets.get(
            self.pref.get("esm_agn", "DISABLED"), None
        )
        self.esm_dict["HISCALL"] = self.fkey_widgets.get(
            self.pref.get("esm_hiscall", "DISABLED"), None
        )
        self.esm_dict["MYCALL"] = self.fkey_widgets.get(
            self.pref.get("esm_mycall", "DISABLED"), None
        )
        self.esm_dict["QSOB4"] = self.fkey_widgets.get(
            self.pref.get("esm_qsob4", "DISABLED"), None
        )

        self.update_rtc_xml()

        if self.pref.get("useserver", False) is True:
            self.server_icon.show()
            self.server_icon.setPixmap(self.redserver)
        else:
            self.server_icon.hide()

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
        self.show_CW_macros()

    def show_CW_macros(self) -> None:
        """
        Show/Hide the macro buttons.

        Parameters
        ----------
        None

        Returns
        -------
        None
        """
        self.voice_output_available = has_output_device(self._radio_sound_output())
        is_phone_mode = self._is_phone_mode()
        hide_for_missing_audio = is_phone_mode and not self.voice_output_available

        for function_key in self.fkey_widgets.values():
            function_key.setEnabled(not hide_for_missing_audio)

        if self.pref.get("cw_macros") and not hide_for_missing_audio:
            self.Button_Row1.show()
            self.Button_Row2.show()
        else:
            self.Button_Row1.hide()
            self.Button_Row2.hide()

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
        self.show_command_buttons()

    def show_command_buttons(self) -> None:
        """
        Show/Hide the command buttons depending on the preference.

        Parameters
        ----------
        None

        Returns
        -------

        """

        if self.pref.get("command_buttons", False) is True:
            self.Command_Buttons.show()
        else:
            self.Command_Buttons.hide()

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

    def entry_field_changed(self) -> None:
        """Update the live contact status after an exchange box changes."""
        self._refresh_live_contact_status()

    def callsign_changed(self) -> None:
        """
        Called when text in the callsign field has changed.
        Upper-case it, strip out any spaces, and update the dupe state.

        Commands and lookups run when the operator ends the call with SPACE
        or leaves the field, see callsign_command() and callsign_commit().

        Parameters
        ----------
        None

        Returns
        -------
        None
        """
        if self.auto_cq is True:
            self.stop_cw()
            self.voice_process.stop_voice()
        self.get_sn()
        if self.pref.get("sandpqsy") is True and self.radioButton_sp.isChecked():
            self.sandpfreq = int(self.radio_state.get("vfoa", 0))
        text = self.callsign.text()
        text = text.upper()
        position = self.callsign.cursorPosition()
        stripped_text = text.strip().replace(" ", "")
        self.callsign.setText(stripped_text)
        self.callsign.setCursorPosition(position)

        cmd = {}
        cmd["cmd"] = "CALLCHANGED"
        cmd["call"] = stripped_text
        if self.bandmap_window:
            self.bandmap_window.msg_from_main(cmd)
        if self.log_window:
            self.log_window.msg_from_main(cmd)
        if self.check_window:
            self.check_window.msg_from_main(cmd)
        if stripped_text:
            self.check_callsign(stripped_text)
        else:
            self._refresh_live_contact_status()
        if (
            self.contest
            and self.use_call_history
            and hasattr(self.contest, "populate_history_info_line")
        ):
            self.contest.populate_history_info_line()

    def callsign_command(self) -> None:
        """Run the callsign that was just typed, ended by a SPACE.

        The callsign box doubles as a command line: a mode, a frequency, or
        one of the "OPON"/"ROVE"/"HELP" commands.  An empty box first takes
        the spot near the VFO.  Anything else is a call, and that just steps
        into the first exchange field -- looking it up is the focus handler's
        business, see callsign_commit().
        """
        stripped_text = self.callsign.text().upper().strip()
        if not stripped_text and self.grab_spot():
            stripped_text = self.callsign.text().upper().strip()
        if stripped_text in ["CW", "RTTY", "SSB", "FM", "AM", "LSB", "USB"]:
            self.change_mode(stripped_text)
            return
        if stripped_text == "OPON":
            not1mm.actions.OPON(self)
            self.clearinputs()
            return
        if stripped_text == "ROVE":
            self.get_rover()
            self.clearinputs()
            return
        if stripped_text == "HELP":
            self.show_help_dialog()
            self.clearinputs()
            return
        if self.is_floatable(stripped_text):
            self.change_freq(stripped_text)
            self.clearinputs()
            return
        # Not a command: step into the first exchange field.  The lookup runs
        # when the callsign loses focus (see entry_focus_out).
        self.next_field.setFocus()

    def callsign_commit(self) -> None:
        """Look up the call the operator has left behind in the callsign box.

        Runs on the way out of the field, whether the operator left it with
        SPACE, TAB or a mouse click, and pre-fills what the contest can from
        the answer.
        """
        text = self.callsign.text().upper()
        if not text:
            return
        cmd = {}
        cmd["cmd"] = "LOOKUP_CALL"
        cmd["call"] = text
        if self.lookup_service:
            self.lookup_service.msg_from_main(cmd)
        if self.contest:
            if self.use_call_history and hasattr(self.contest, "check_call_history"):
                self.contest.check_call_history()
                self._refresh_live_contact_status()

    def grab_spot(self) -> bool:
        """
        Put the call of the spot near the VFO in the empty callsign field.

        Parameters
        ----------
        None

        Returns
        -------
        bool
        True if the call was put in the field.
        """
        # Do not take the CQ marker as a call.
        if self.spot_near and self.spot_near != "CQ" and not self.callsign.text():
            cmd = {}
            cmd["cmd"] = "CHANGECALL"
            cmd["call"] = self.spot_near
            self.dockwidget_message(cmd)
            return True
        return False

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
        self.set_band_indicator(band)
        self.radio_state["vfoa"] = vfo
        self.radio_state["band"] = band
        self.contact["Band"] = self.radio_state["logged_band"]
        self.set_window_title()
        self.clearinputs()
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
                        self.cwspeed_spinbox_changed()
                        self.rig_control.set_cw_send(True)
            else:
                self.setmode("CW")
                self.radio_state["mode"] = "CW"
                band = getband(str(self.radio_state.get("vfoa", "0.0")))
                self.set_band_indicator(band)
            self.set_window_title()
            self.clearinputs()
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
            self.set_band_indicator(band)
            self.set_window_title()
            self.clearinputs()
            self.macros.read()
            return
        if mode in ("FM", "NFM"):
            self.radio_state["mode"] = "FM"
            if self.rig_control and self.rig_control.online:
                self.rig_control.set_mode("FM")
            self.setmode("FM")
            band = getband(str(self.radio_state.get("vfoa", "0.0")))
            self.set_band_indicator(band)
            self.set_window_title()
            self.clearinputs()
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
                self.set_band_indicator(band)
            self.set_window_title()
            self.clearinputs()
            self.macros.read()
            return
        if mode in ["AM", "FM", "LSB", "USB"]:
            if self.rig_control:
                if self.rig_control.online:
                    self.rig_control.set_mode(mode)
            else:
                self.setmode(mode)
                band = getband(str(self.radio_state.get("vfoa", "0.0")))
                self.set_band_indicator(band)
            self.set_window_title()
            self.clearinputs()
            self.macros.read()

    @property
    def is_dupe(self) -> bool:
        """Whether the call in the entry window is a dupe right now.

        The answer lives in the last :class:`ContactInfo`; the call field, the
        ESM logic and the logger read it from here.
        """
        info = getattr(self, "_contact_info", None)
        return bool(info.is_dupe) if info is not None else False

    def set_dupe_indicator(self, text: str, stylesheet: str = "") -> None:
        """Show the dupe/invalid/mult status."""
        self.dupe_indicator.setText(text)
        self.dupe_indicator.setStyleSheet(stylesheet)
        self.callsign.setStyleSheet(stylesheet)

    def _show_contact_status(self, info) -> None:
        """Paint the status in priority order: invalid, dupe, new mult, blank.

        Invalid and dupe use the alert (red) color here because the operator
        is about to work a contact that does not count. In the bandmap and
        cluster window those states use the unobtrusive worked color instead
        so they do not distract from the more interesting spots.
        """
        if info is None or self.spot_colors is None:
            self.set_dupe_indicator("")
            return

        colors = self.spot_colors
        message, style = "", ""
        if info.is_invalid:
            message, style = "Invalid", f"color: {colors.alert.name()};"
        elif info.is_dupe:
            message, style = "Dupe", f"color: {colors.alert.name()};"
        else:
            new_mults = [str(mult.value) for mult in info.mults if mult.is_new]
            if new_mults:
                if len(new_mults) >= 3:
                    prefix, style = (
                        "Triple Mult",
                        f"color: {colors.mult3.name()};",
                    )
                elif len(new_mults) == 2:
                    prefix, style = (
                        "Double Mult",
                        f"color: {colors.mult2.name()};",
                    )
                else:
                    prefix, style = "New Mult", f"color: {colors.mult1.name()};"
                message = f"{prefix}: {', '.join(new_mults)}"
        self.set_dupe_indicator(info.reason or message, style)

    def _entry_contact_snapshot(self, callsign: str) -> dict:
        """A contact dict projected from the current entry window."""
        empty = getattr(getattr(self, "database", None), "empty_contact", None)
        snapshot = dict(empty) if isinstance(empty, dict) else {}
        radio = getattr(self, "radio_state", None) or {}
        try:
            vfo = float(radio.get("vfoa", 0.0) or 0.0)
        except (TypeError, ValueError):
            vfo = 0.0
        freq = round(vfo / 1000, 2)
        station = getattr(self, "station", None) or {}
        pref = getattr(self, "pref", None) or {}
        is_run = False
        button = getattr(self, "radioButton_run", None)
        if button is not None:
            checker = getattr(button, "isChecked", None)
            if callable(checker):
                result = checker()
                is_run = result if isinstance(result, bool) else False
        logged_band = radio.get("logged_band")
        if logged_band is None:
            logged_band = get_logged_band(str(vfo))
        snapshot.update(
            {
                "TS": datetime.datetime.now(datetime.UTC).isoformat(" ")[:19],
                "Call": callsign,
                "Freq": freq,
                "QSXFreq": freq,
                "Band": float(logged_band),
                "Mode": radio.get("mode", ""),
                "StationPrefix": station.get("Call", ""),
                "Operator": pref.get("current_op", ""),
                "ContestNR": pref.get("contest", "0"),
                "IsRunQSO": is_run,
                "RoverLocation": getattr(self, "RoverLocation", "") or "",
            }
        )
        contest = getattr(self, "contest", None)
        if contest is None:
            contact_info.fill_country_facts(self, callsign, snapshot, "CQ")
            return snapshot
        snapshot["ContestName"] = contest.cabrillo_name
        contact_info.fill_country_facts(self, callsign, snapshot, contest.ZoneType)
        contest.set_contact_vars(snapshot, self.fields)
        contest.fill_fixed_sent_exchange(snapshot, self.fields)
        contest.prepare_contact(snapshot)
        return snapshot

    def _live_contact_info(self, callsign: str) -> contact_info.ContactInfo:
        """ContactInfo built from the current callsign and exchange boxes."""
        snapshot = self._entry_contact_snapshot(callsign)
        return contact_info.build(
            self,
            self.contest,
            callsign,
            contact=snapshot,
        )

    def _refresh_live_contact_status(self) -> None:
        """Recompute the contact status after an exchange-box keystroke."""
        callsign = self.callsign.text().strip()
        if not callsign:
            self._contact_info = None
            self._entry_prefill = ({}, frozenset())
            self._show_contact_status(None)
            return
        self._contact_info = self._live_contact_info(callsign)
        self._show_contact_status(self._contact_info)

    def check_callsign(self, callsign: str) -> None:
        """
        Check callsign as it's being entered in the big_cty index.

        Everything about the call comes from the contest's contact_info():
        where it is (the country, the zones, a bearing), whether it is a dupe,
        whether it is valid, and whether it is a new multiplier.  With no
        contest loaded there is still the country and the bearing.

        Parameters
        ----------
        callsign : str
        Callsign to check.

        Returns
        -------
        None
        """

        logged_band = self.radio_state.get("logged_band")
        if logged_band is None:
            logged_band = get_logged_band(str(self.radio_state.get("vfoa", 0.0)))
        band = float(logged_band)
        mode = self.radio_state.get("mode", "")
        prefill, mismatched = contact_info.recall_prefill(
            self,
            self.contest,
            callsign,
            band=band,
            mode=mode,
        )
        self._entry_prefill = (prefill, mismatched)
        self.fields.apply_prefill(prefill, mismatched)
        info = self._live_contact_info(callsign)
        self._contact_info = info

        self.contact["CountryPrefix"] = info.prefix
        self.contact["ZN"] = info.zone
        self.contact["Continent"] = info.continent

        if info.prefix:
            self.dx_entity.setText(
                f"{info.prefix}: {info.continent}/{info.entity} "
                f"cq:{info.cq_zone} itu:{info.itu_zone}"
            )
        else:
            self.dx_entity.setText("")

        if (
            self.dxcc_window or self.zone_window or self.multiplier_window
        ) and self.contest is not None:
            mults = {}
            for (slot, _name, _key, _per), mult in zip(
                self.contest.multiplier_slots(), info.mults
            ):
                mults[str(slot)] = "" if mult.value is None else str(mult.value)
            cmd = {
                "cmd": "SCROLLTOMULT",
                "mults": mults,
                "dxcc": "" if info.prefix is None else str(info.prefix),
                "cq": "" if info.cq_zone is None else str(info.cq_zone),
                "itu": "" if info.itu_zone is None else str(info.itu_zone),
            }
            if self.dxcc_window:
                self.dxcc_window.msg_from_main(cmd)
            if self.zone_window:
                self.zone_window.msg_from_main(cmd)
            if self.multiplier_window:
                self.multiplier_window.msg_from_main(cmd)

        if info.beam is not None and info.distance is not None:
            self.heading_distance.setText(
                f"Regional Hdg {info.beam}° LP {reciprocal(info.beam)}° / "
                f"distance {int(info.distance * 0.621371)}mi {info.distance}km"
            )
            if self.rotator_window is not None:
                self.rotator_window.set_requested_azimuth(float(info.beam))
        else:
            self.heading_distance.setText("")

        if (
            self.pref.get("useserver", False) is True
            and self.contest_settings.get("OperatorCategory", "") in ("MULTI-OP")
            and self.contest_settings.get("TransmitterCategory", "")
            not in ("ONE", "SWL")
        ):
            cmd = {}
            cmd["cmd"] = "ISDUPE"
            cmd["Operator"] = self.pref.get("current_op", "")
            cmd["NetBiosName"] = socket.gethostname()
            cmd["Call"] = callsign
            cmd["Band"] = band
            cmd["Mode"] = mode
            try:
                self.server_channel.send_as_json(cmd)
            except OSError as err:
                logger.warning("%s", err)

        self._show_contact_status(info)

    def setmode(self, mode: str) -> None:
        """Call when the mode changes."""
        if mode in ("CW", "CW-U", "CW-L", "CWR", "CW-R"):
            if self.current_mode != "CW":
                self.current_mode = "CW"
                if self.contest and self.contest.name != "QSO_PARTY_SN":
                    self.set_rst("599")
                    self.macros.read()
                    if (
                        self.contest.name == "ICWC Medium Speed Test"
                        and self.callsign.text()
                    ):
                        self.check_callsign(self.callsign.text())
                self.show_CW_macros()
            return

        if mode in ("FM", "NFM"):
            if self.current_mode != "FM":
                self.current_mode = "FM"
                if self.contest and self.contest.name != "QSO_PARTY_SN":
                    self.set_rst("59")
                self.macros.read()
                self.show_CW_macros()
            return
        if mode in ("LSB", "USB", "SSB", "AM"):
            if self.current_mode != "SSB":
                self.current_mode = "SSB"
                if self.contest and self.contest.name != "QSO_PARTY_SN":
                    self.set_rst("59")
                self.macros.read()
                self.show_CW_macros()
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
                self.set_rst("599")
            self.macros.read()
            self.show_CW_macros()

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
        if self.auto_cq is True:
            total_duration = self.auto_cq_time - self.auto_cq_then
            elapsed_duration = now - self.auto_cq_then
            if total_duration.total_seconds() > 0:
                percentage_complete = int(
                    (elapsed_duration.total_seconds() / total_duration.total_seconds())
                    * 100
                )
                percentage_complete = min(100, percentage_complete)
                self.cwprogressBar.setValue(100 - percentage_complete)

            if now > self.auto_cq_time:
                self.auto_cq_then = now
                self.auto_cq_time = now + datetime.timedelta(
                    milliseconds=self.auto_cq_delay
                )
                self.process_function_key(self.F1)
        if now > self.server_seen:
            self.server_icon.setPixmap(self.redserver)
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
        for signal, slot in (
            (vfo.freq_change, self._on_active_vfo_freq_change),
            (vfo.band_change, self._on_active_vfo_band_change),
            (vfo.mode_change, self._on_active_vfo_mode_change),
            (vfo.bw_change, self._on_active_vfo_bw_change),
            (vfo.online, self._on_active_vfo_online),
        ):
            try:
                signal.disconnect(slot)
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
            self.contact["Band"] = vfo.logged_band
            self.update_band_memory(
                self._vfo_memory_key(vfo), str(vfo.freq), band=vfo.band
            )
        self._active_vfo_band = vfo.band
        self.set_band_indicator(vfo.band)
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
                self.n1mm.radio_info["IsRunning"] = str(
                    self.pref.get("run_state", False)
                )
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
            and self.radioButton_sp.isChecked()
            and max(int(freq), self.sandpfreq) - min(int(freq), self.sandpfreq) > 500
        ):
            self.clearinputs()
        if (
            self.pref.get("run_to_sp_on_qsy", False) is True
            and self.radioButton_run.isChecked()
            and self.cq_freq
            and abs(int(freq) - self.cq_freq) > 500
        ):
            self.set_running(False)
        self.contact["Band"] = vfo.logged_band
        self.set_band_indicator(vfo.band)
        self._update_vfo_label(vfo)
        self.update_band_memory(self._vfo_memory_key(vfo), str(vfo.freq), band=vfo.band)
        self._publish_active_vfo(vfo)

    def _on_active_vfo_band_change(self, band: str) -> None:
        vfo = self._active_vfo()
        if vfo is None or vfo is not self._bound_vfo:
            return
        if self._active_vfo_band != band:
            self._active_vfo_band = band
            self.set_band_indicator(band)
            self.mark_multiplier_windows_dirty()

    def _on_active_vfo_mode_change(self, mode: str) -> None:
        vfo = self._active_vfo()
        if vfo is None or vfo is not self._bound_vfo:
            return
        self._apply_vfo_mode(mode)
        self.set_band_indicator(vfo.band)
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
            contest.interface()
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
    window.callsign.setFocus()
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
