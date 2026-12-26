"""
not1mm Contest logger
Email: michael.bridak@gmail.com
GPL V3
Class: VfoWindow
Purpose: Provide onscreen widget that interacts with DIY VFO knob and remote rig.
"""

# 115200 pico default speed
# usb-Raspberry_Pi_Pico_E6612483CB1B242A-if00
# usb-Raspberry_Pi_Pico_W_E6614C311B331139-if00

import logging
import os
import sys

import serial
from PyQt6 import QtWidgets
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QPalette
from PyQt6.QtWidgets import QDockWidget

from not1mm import fsutils
from not1mm.lib.i18n import load_ui

logger: logging.Logger = logging.getLogger(__name__)


class VfoWindow(QDockWidget):
    """The VFO window, displaying and controlling one tracked radio VFO."""

    old_vfo: int = 0
    old_pico: str = ""
    message_shown: bool = False
    current_palette: QPalette | None = None
    device_reconnect: bool = False
    vfowindow_closed = pyqtSignal()

    def __init__(self, action, radio=None):
        super().__init__()
        self.action = action
        load_ui(self, fsutils.APP_DATA_PATH / "vfo.ui")
        self.setWindowTitle("VFO")
        self.radio = None
        self._tracked_vfo = None
        self._manual_tracking = False
        self.old_vfo = 0
        self.old_pico = ""
        self.device_reconnect = False
        self.lcdNumber.display(0)
        self.timer: QTimer = QTimer(self)
        self.timer.timeout.connect(self.getwaiting)
        self.timer.start(100)
        self.pico: serial.Serial | None = None
        self.usb_devices = set()
        self.visibilityChanged.connect(self.window_state_changed)
        self.setup_serial()
        self._install_context_menu()
        self.set_radio(radio)

    def _install_context_menu(self) -> None:
        widgets = [self, *self.findChildren(QtWidgets.QWidget)]
        for widget in widgets:
            widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            widget.customContextMenuRequested.connect(self._context_menu_requested)

    def _context_menu_requested(self, pos) -> None:
        widget = self.sender()
        if isinstance(widget, QtWidgets.QWidget):
            global_pos = widget.mapToGlobal(pos)
        else:
            global_pos = self.mapToGlobal(pos)
        self._show_vfo_menu(global_pos)

    def _build_vfo_menu(self) -> QtWidgets.QMenu:
        menu = QtWidgets.QMenu(self)
        vfos = list(getattr(self.radio, "vfos", ()) if self.radio else ())
        current = menu.addAction("Current")
        current.setCheckable(True)
        current.setChecked(not self._manual_tracking)
        current.setEnabled(bool(vfos))
        current.triggered.connect(lambda _checked=False: self.track_current())
        if not vfos:
            return menu
        for vfo in vfos:
            action = menu.addAction(vfo.label)
            action.setCheckable(True)
            action.setChecked(self._manual_tracking and vfo is self._tracked_vfo)
            action.triggered.connect(
                lambda _checked=False, tracked=vfo: self.track_vfo(tracked, manual=True)
            )
        return menu

    def _show_vfo_menu(self, global_pos) -> None:
        menu = self._build_vfo_menu()
        menu.exec(global_pos)
        menu.deleteLater()

    def set_radio(self, radio) -> None:
        """Attach to a Radio controller, usually the main window's."""
        if self.radio is not None:
            for signal, slot in (
                (self.radio.vfos_changed, self._on_vfos_changed),
                (self.radio.active_vfo_changed, self._on_active_vfo_changed),
            ):
                try:
                    signal.disconnect(slot)
                except (TypeError, RuntimeError):
                    ...
        self._disconnect_tracked_vfo()
        self.radio = radio
        self._manual_tracking = False
        if radio is not None:
            radio.vfos_changed.connect(self._on_vfos_changed)
            radio.active_vfo_changed.connect(self._on_active_vfo_changed)
        self._choose_default_vfo()

    def _disconnect_tracked_vfo(self) -> None:
        if self._tracked_vfo is None:
            return
        try:
            self._tracked_vfo.freq_change.disconnect(self._on_tracked_freq_change)
        except (TypeError, RuntimeError):
            ...
        self._tracked_vfo = None

    def _choose_default_vfo(self) -> None:
        if self.radio is None:
            self._disconnect_tracked_vfo()
            self.setWindowTitle("VFO")
            self.old_vfo = 0
            self.showNumber(0)
            return
        vfo = getattr(self.radio, "active_vfo", None)
        if vfo is None and self.radio.vfos:
            vfo = self.radio.vfos[0]
        if vfo is not None:
            self.track_vfo(vfo, manual=False)
        else:
            self._disconnect_tracked_vfo()
            self.setWindowTitle("VFO")
            self.old_vfo = 0
            self.showNumber(0)

    def _on_active_vfo_changed(self, _old, new) -> None:
        if new is None:
            return
        if not self._manual_tracking or self._tracked_vfo not in getattr(
            self.radio, "vfos", ()
        ):
            self.track_vfo(new, manual=False)

    def _on_vfos_changed(self) -> None:
        if self.radio is None:
            return
        if self._tracked_vfo not in self.radio.vfos:
            self._manual_tracking = False
            self._choose_default_vfo()

    def track_current(self) -> None:
        """Follow whichever VFO is currently selected by the main input."""
        self._manual_tracking = False
        if self.radio is None:
            return
        vfo = getattr(self.radio, "active_vfo", None)
        if vfo is None and self.radio.vfos:
            vfo = self.radio.vfos[0]
        if vfo is not None:
            if vfo is self._tracked_vfo:
                self.setWindowTitle(vfo.label)
            else:
                self.track_vfo(vfo, manual=False)

    def track_vfo(self, vfo, manual: bool = True) -> None:
        """Follow a VFO's frequency updates and control that same VFO."""
        if vfo is self._tracked_vfo:
            self._manual_tracking = self._manual_tracking or manual
            self.setWindowTitle(vfo.label)
            return
        self._disconnect_tracked_vfo()
        self._tracked_vfo = vfo
        self._manual_tracking = manual
        vfo.freq_change.connect(self._on_tracked_freq_change)
        self.setWindowTitle(vfo.label)
        self.showNumber(vfo.freq)
        self._write_knob(vfo.freq, force=True)

    def _on_tracked_freq_change(self, freq: int) -> None:
        self.showNumber(freq)
        self._write_knob(freq)

    def _write_knob(self, freq: int, force: bool = False) -> None:
        if self.pico is None or freq <= 0:
            return
        if not force and not self.device_reconnect and freq == self.old_vfo:
            return
        self.old_vfo = freq
        self.device_reconnect = False
        try:
            self.pico.write(f"F {freq}\r".encode())
        except OSError:
            logger.critical("Unable to write to serial device.")
        except AttributeError:
            logger.critical("Unable to write to serial device.")

    def discover_device(self) -> str | None:
        """
        Poll all serial devices looking for correct one.

        Rummage thru /dev/serial/by-id/ looking for Raspberry Picos
        Ask each if it's a vfoknob.
        Return the device ID if it is, or None if not found.
        """

        devices: list[str] | None = self.get_devices()
        data: bytes | None = None
        if devices is None:
            return None
        if sys.platform == "darwin":
            usb_devices = {device for device in devices if "usb" in device}
            new_usb_devices = usb_devices - self.usb_devices
            self.usb_devices = usb_devices
            if len(new_usb_devices) == 0:
                return None
            logger.debug(f"new_usb_devices: {new_usb_devices}")
            for device in new_usb_devices:
                try:
                    with serial.Serial("/dev/" + device, 115200) as ser:
                        logger.debug(f"trying usb device: {device}")
                        ser.timeout = 1.0
                        ser.write(b"whatareyou\r")
                        data = ser.readline()
                except serial.serialutil.SerialException as ex:
                    logger.debug(f"writing usb_device: {device} failed: {ex}")
                    return None
                if "vfoknob" in data.decode().strip():
                    return "/dev/" + device
            return None
        for device in devices:
            if "usb-Raspberry_Pi_Pico" in device:
                try:
                    with serial.Serial("/dev/serial/by-id/" + device, 115200) as ser:
                        ser.timeout = 1000
                        ser.write(b"whatareyou\r")
                        data = ser.readline()
                except serial.serialutil.SerialException:
                    return None
                if "vfoknob" in data.decode().strip():
                    return "/dev/serial/by-id/" + device

    def get_devices(self) -> list[str] | None:
        try:
            if sys.platform != "darwin":
                return os.listdir("/dev/serial/by-id")
            return os.listdir("/dev/")
        except FileNotFoundError:
            return None
        return None

    def window_state_changed(self) -> None:
        """Setup vfo knob if window is toggled on"""

        if self.isVisible():
            self.setup_serial()

    def setup_serial(self, supress_msg=False) -> None:
        """
        Setup the device returned by discover_device()
        Or display message saying we didn't find one.
        """

        if not self.isVisible():
            return

        device: str | None = self.discover_device()
        if device is not None:
            try:
                self.pico: serial.Serial = serial.Serial(device, 115200)
                self.pico.timeout = 100
                self.lcdNumber.setStyleSheet("QLCDNumber { color: green; }")
                self.device_reconnect: bool = True
                if self._tracked_vfo is not None and self._tracked_vfo.freq > 0:
                    self._write_knob(self._tracked_vfo.freq, force=True)
            except OSError:
                if self.message_shown is False and supress_msg is False:
                    self.message_shown: bool = True
                self.lcdNumber.setStyleSheet("QLCDNumber { color: red; }")
        else:
            if self.message_shown is False and supress_msg is False:
                self.message_shown: bool = True
            self.lcdNumber.setStyleSheet("QLCDNumber { color: red; }")

    def msg_from_main(self, msg_dict) -> None:
        """Compatibility sink; tracked VFO signals drive the display."""
        return

    def showNumber(self, the_number: int | str) -> None:
        """Display vfo value with dots"""
        dvfo: str = str(the_number)
        if len(dvfo) > 6:
            dnum: str = f"{dvfo[: len(dvfo) - 6]}.{dvfo[-6:-3]}.{dvfo[-3:]}"
            self.lcdNumber.display(dnum)
        elif dvfo:
            self.lcdNumber.display(dvfo)

    def getwaiting(self) -> None:
        """
        Get the USB VFO knob state.
        Tune the tracked VFO when the knob moves.
        """
        try:
            if self.pico is not None:
                self.pico.write(b"f\r")
                while self.pico.in_waiting:
                    result: str = self.pico.read(self.pico.in_waiting).decode().strip()
                    if self.old_pico != result:
                        self.old_pico = result
                        self.showNumber(result)
                        if self.radio is not None and self._tracked_vfo is not None:
                            try:
                                self.radio.set_vfo(result, self._tracked_vfo)
                            except KeyError:
                                ...
            else:
                self.setup_serial(supress_msg=True)
        except OSError:
            logger.critical("Unable to write to serial device.")
            self.pico: serial.Serial | None = None
        except AttributeError:
            logger.critical("Unable to write to serial device.")
            self.pico: serial.Serial | None = None

    def show_message_box(self, message: str) -> None:
        """
        Display an alert box with the supplied message.
        """
        message_box: QtWidgets.QMessageBox = QtWidgets.QMessageBox()
        if self.current_palette is not None:
            message_box.setPalette(self.current_palette)
        message_box.setIcon(QtWidgets.QMessageBox.Icon.Information)
        message_box.setText(message)
        message_box.setWindowTitle("Information")
        message_box.setStandardButtons(QtWidgets.QMessageBox.StandardButton.Ok)
        _ = message_box.exec()

    def closeEvent(self, event) -> None:
        parent = self.parent()
        if parent is not None and parent.main_window_closing is False:
            self.action.setChecked(False)
        self.vfowindow_closed.emit()
        event.accept()
