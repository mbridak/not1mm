"""Settings Dialog Class"""

import logging

from PyQt6 import QtCore, QtWidgets

from not1mm import fsutils
from not1mm.lib.i18n import available_languages, load_ui
from not1mm.lib.preferences import (
    Preferences,
    SECTION_CLUSTERS,
    SECTION_RADIOS,
    SECTION_ROTATORS,
    default_cluster_entry,
    default_radio_entry,
    default_rotator_entry,
    normalize_cluster_entry,
    normalize_preferences,
    normalize_radio_entry,
    normalize_rotator_entry,
    unique_key,
)

try:
    import sounddevice as sd
except OSError:
    sd = None


def _set_combo_text(combo: QtWidgets.QComboBox, value: str) -> None:
    index = combo.findText(value)
    if index == -1:
        combo.addItem(value)
        index = combo.count() - 1
    combo.setCurrentIndex(index)


def _parse_port(text: str, default: int) -> int:
    try:
        value = int(str(text).strip())
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


class BaseInstancePage(QtWidgets.QGroupBox):
    """Common name/remove header and group-box behavior for a config entry."""

    remove_requested = QtCore.pyqtSignal(object)
    name_changed = QtCore.pyqtSignal(str)

    kind_label = "Entry"
    ui_file = ""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.key = ""
        load_ui(self, fsutils.APP_DATA_PATH / self.ui_file)
        self.remove_button.clicked.connect(self._remove_clicked)
        self.name_edit.textChanged.connect(self._update_title)

    def _update_title(self, text: str) -> None:
        self.setTitle(text.strip() or self.key or self.kind_label)
        self.name_changed.emit(text)

    def _remove_clicked(self) -> None:
        self.remove_requested.emit(self)

    def set_removable(self, removable: bool) -> None:
        self.remove_button.setEnabled(bool(removable))

    def set_key(self, key: str) -> None:
        self.key = str(key)
        self._update_title(self.name_edit.text())

    def _set_name(self, name: str) -> None:
        self.name_edit.blockSignals(True)
        self.name_edit.setText(name)
        self.name_edit.blockSignals(False)
        self._update_title(name)

    def display_name(self) -> str:
        return self.name_edit.text().strip()

    def focus_name(self) -> None:
        self.name_edit.setFocus()
        self.name_edit.selectAll()


class RadioSettingsPage(BaseInstancePage):
    """Settings for one radio: CAT, CW keying and sound devices."""

    kind_label = "Radio"
    ui_file = "radio_settings.ui"

    def __init__(self, output_devices=None, input_devices=None, parent=None):
        super().__init__(parent)
        self._defaults = default_radio_entry()

        self.sounddevice_tx.clear()
        self.sounddevice_tx.addItems(self._device_options(output_devices))
        self.sounddevice_rx.clear()
        self.sounddevice_rx.addItems(self._device_options(input_devices))

        self.cat_group = QtWidgets.QButtonGroup(self)
        self.cat_group.setExclusive(True)
        self._cat_buttons = {
            "rigctld": self.userigctld_radioButton,
            "flrig": self.useflrig_radioButton,
            "tci": self.usetci_radioButton,
            "none": self.radioButton,
        }
        for button in self._cat_buttons.values():
            self.cat_group.addButton(button)

        self.cw_group = QtWidgets.QButtonGroup(self)
        self.cw_group.setExclusive(True)
        self._cw_buttons = {
            "none": self.usecwnone_radioButton,
            "cat": self.usecwviacat_radioButton,
            "cwdaemon": self.usecwdaemon_radioButton,
            "winkeyer": self.usepywinkeyer_radioButton,
            "winkeyer_serial": self.usewinkeyerserial_radioButton,
        }
        for button in self._cw_buttons.values():
            self.cw_group.addButton(button)
            button.toggled.connect(self._update_cw_fields)
        self._populate_serial_ports()

    @staticmethod
    def _serial_port_options() -> list[str]:
        options = []
        try:
            from serial.tools import list_ports

            for port in sorted(list_ports.comports(), key=lambda p: p.device):
                if port.device and port.device not in options:
                    options.append(port.device)
        except Exception:
            pass
        return options

    def _populate_serial_ports(self) -> None:
        self.cwserial_field.clear()
        for dev in self._serial_port_options():
            self.cwserial_field.addItem(dev)

    @staticmethod
    def _device_options(devices) -> list[str]:
        options = ["default"]
        for name in devices or ():
            if name and name not in options:
                options.append(name)
        return options

    def _checked_cat(self) -> str:
        button = self.cat_group.checkedButton()
        for cat, candidate in self._cat_buttons.items():
            if candidate is button:
                return cat
        return "none"

    def _set_checked_cat(self, value: str) -> None:
        self._cat_buttons.get(value, self.radioButton).setChecked(True)

    def _checked_cw_type(self) -> str:
        button = self.cw_group.checkedButton()
        for cw_type, candidate in self._cw_buttons.items():
            if candidate is button:
                return cw_type
        return "none"

    def _set_checked_cw_type(self, value: str) -> None:
        self._cw_buttons.get(value, self.usecwnone_radioButton).setChecked(True)
        self._update_cw_fields()

    def _update_cw_fields(self) -> None:
        cw_type = self._checked_cw_type()
        if cw_type == "cwdaemon":
            self.cwip_field.setEnabled(True)
            self.cwport_field.setEnabled(True)
            self.cwserial_field.setEnabled(False)
            self.cwip_field.setPlaceholderText("localhost")
            self.cwport_field.setPlaceholderText("6789")
            tooltip = "Usually 6789 for cwdaemon."
        elif cw_type == "winkeyer":
            self.cwip_field.setEnabled(True)
            self.cwport_field.setEnabled(True)
            self.cwserial_field.setEnabled(False)
            self.cwip_field.setPlaceholderText("localhost")
            self.cwport_field.setPlaceholderText("8000")
            tooltip = "Usually 8000 for Winkeyer (RPC)."
        elif cw_type == "winkeyer_serial":
            self.cwip_field.setEnabled(False)
            self.cwport_field.setEnabled(False)
            self.cwserial_field.setEnabled(True)
            self.cwip_field.setPlaceholderText("")
            self.cwport_field.setPlaceholderText("")
            tooltip = "CW keying goes directly to the WinKeyer serial port (1200 8N2)."
        elif cw_type == "cat":
            self.cwip_field.setEnabled(False)
            self.cwport_field.setEnabled(False)
            self.cwserial_field.setEnabled(False)
            self.cwip_field.setPlaceholderText("")
            self.cwport_field.setPlaceholderText("")
            tooltip = "CW keying goes through the CAT connection."
        else:
            self.cwip_field.setEnabled(False)
            self.cwport_field.setEnabled(False)
            self.cwserial_field.setEnabled(False)
            self.cwip_field.setPlaceholderText("")
            self.cwport_field.setPlaceholderText("")
            tooltip = "CW keying is disabled for this radio."
        is_serial = cw_type == "winkeyer_serial"
        self.cwkeymode_field.setEnabled(is_serial)
        self.cwkeyout_field.setEnabled(is_serial)
        self.cwpaddleswap_check.setEnabled(is_serial)
        self.cwautospace_check.setEnabled(is_serial)
        self.cwctspacing_check.setEnabled(is_serial)
        self.cwport_field.setToolTip(tooltip)

    def load(self, key: str, entry: object) -> None:
        entry = normalize_radio_entry(str(key), entry)
        self.set_key(str(key))
        self._set_name(entry["name"])
        self._set_checked_cat(entry["cat"])
        self.rigcontrolip_field.setText(entry["host"])
        self.rigcontrolport_field.setText(str(entry["port"]))
        self.catpoll_field.setValue(entry["poll_interval"])
        self._set_checked_cw_type(entry["cw_type"])
        self.cwip_field.setText(entry["cw_host"])
        self.cwport_field.setText(str(entry["cw_port"]))
        _set_combo_text(self.cwserial_field, entry["cw_serial_port"])
        _set_combo_text(self.cwkeymode_field, entry["cw_key_mode"])
        _set_combo_text(self.cwkeyout_field, entry["cw_key_out"])
        self.cwpaddleswap_check.setChecked(entry["cw_paddle_swap"])
        self.cwautospace_check.setChecked(entry["cw_auto_space"])
        self.cwctspacing_check.setChecked(entry["cw_ct_spacing"])
        _set_combo_text(self.sounddevice_tx, entry["sound_output"])
        _set_combo_text(self.sounddevice_rx, entry["sound_input"])

    def to_dict(self) -> dict:
        defaults = self._defaults
        return {
            "name": self.display_name(),
            "cat": self._checked_cat(),
            "host": self.rigcontrolip_field.text().strip() or defaults["host"],
            "port": _parse_port(self.rigcontrolport_field.text(), defaults["port"]),
            "poll_interval": self.catpoll_field.value(),
            "cw_type": self._checked_cw_type(),
            "cw_host": self.cwip_field.text().strip() or defaults["cw_host"],
            "cw_port": _parse_port(self.cwport_field.text(), defaults["cw_port"]),
            "cw_serial_port": self.cwserial_field.currentText().strip()
            or defaults["cw_serial_port"],
            "cw_key_mode": self.cwkeymode_field.currentText() or defaults["cw_key_mode"],
            "cw_key_out": self.cwkeyout_field.currentText() or defaults["cw_key_out"],
            "cw_paddle_swap": self.cwpaddleswap_check.isChecked(),
            "cw_auto_space": self.cwautospace_check.isChecked(),
            "cw_ct_spacing": self.cwctspacing_check.isChecked(),
            "sound_output": self.sounddevice_tx.currentText() or "default",
            "sound_input": self.sounddevice_rx.currentText() or "default",
        }


class RotatorSettingsPage(BaseInstancePage):
    """Settings for one rotator."""

    kind_label = "Rotator"
    ui_file = "rotator_settings.ui"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._defaults = default_rotator_entry()

    def load(self, key: str, entry: object) -> None:
        entry = normalize_rotator_entry(str(key), entry)
        self.set_key(str(key))
        self._set_name(entry["name"])
        self.rotctld_address_2.setText(entry["host"])
        self.rotctld_port_2.setText(str(entry["port"]))

    def to_dict(self) -> dict:
        defaults = self._defaults
        return {
            "name": self.display_name(),
            "host": self.rotctld_address_2.text().strip() or defaults["host"],
            "port": _parse_port(self.rotctld_port_2.text(), defaults["port"]),
        }


class ClusterSettingsPage(BaseInstancePage):
    """Settings for one DX cluster."""

    kind_label = "Cluster"
    ui_file = "cluster_settings.ui"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._defaults = default_cluster_entry()

    def load(self, key: str, entry: object) -> None:
        entry = normalize_cluster_entry(str(key), entry)
        self.set_key(str(key))
        self._set_name(entry["name"])
        self.cluster_server_field.setText(entry["host"])
        self.cluster_port_field.setText(str(entry["port"]))
        self.cluster_login_field.setText(entry["login"])
        self.cluster_password_field.setText(entry["password"])
        self.cluster_filter.setText(entry["filter"])
        _set_combo_text(self.cluster_mode, entry["mode"])

    def to_dict(self) -> dict:
        defaults = self._defaults
        return {
            "name": self.display_name(),
            "host": self.cluster_server_field.text().strip() or defaults["host"],
            "port": _parse_port(self.cluster_port_field.text(), defaults["port"]),
            "login": self.cluster_login_field.text(),
            "password": self.cluster_password_field.text(),
            "filter": self.cluster_filter.text(),
            "mode": self.cluster_mode.currentText() or "OPEN",
        }


class Settings(QtWidgets.QDialog):
    """Settings dialog"""

    def __init__(self, app_data_path, pref, parent=None):
        """initialize dialog"""
        super().__init__(parent)
        self.logger = logging.getLogger(__name__)
        load_ui(self, app_data_path / "configuration.ui")
        self.setWindowFlag(QtCore.Qt.WindowType.WindowStaysOnTopHint, True)
        # self.tabWidget.setTabVisible(5, False)
        # self.group_tab.hide()
        self.buttonBox.accepted.connect(self._on_accept)
        self.preference = pref
        normalize_preferences(self.preference)
        if sd:
            try:
                self.devices = sd.query_devices()
            except Exception:  # noqa: BLE001 - unavailable audio backend
                self.logger.debug("Unable to query sound devices", exc_info=True)
                self.devices = []
        else:
            self.devices = []
        self._output_devices = [
            device.get("name")
            for device in self.devices
            if device.get("max_output_channels") and device.get("name")
        ]
        self._input_devices = [
            device.get("name")
            for device in self.devices
            if device.get("max_input_channels") and device.get("name")
        ]
        self.radio_pages = []
        self.rotator_pages = []
        self.cluster_pages = []
        self.add_radio_button.clicked.connect(self._add_radio)
        self.add_rotator_button.clicked.connect(self._add_rotator)
        self.add_cluster_button.clicked.connect(self._add_cluster)
        self.setup()

    def setup(self):
        """setup dialog"""

        self.send_rtc_scores.setChecked(
            bool(self.preference.get("send_rtc_scores", False))
        )

        value = self.preference.get("rtc_url", "")
        index = self.rtc_url.findText(value)
        if index != -1:
            self.rtc_url.setCurrentIndex(index)

        self.rtc_user.setText(str(self.preference.get("rtc_user", "")))
        self.rtc_pass.setText(str(self.preference.get("rtc_pass", "")))
        self.rtc_interval.setText(str(self.preference.get("rtc_interval", "2")))

        self.auto_cq_delay.setText(str(self.preference.get("auto_cq_interval", "15")))

        self.connect_to_server.setChecked(bool(self.preference.get("useserver", False)))
        self.be_the_master.setChecked(bool(self.preference.get("im_the_master", False)))

        self.use_call_history.setChecked(
            bool(self.preference.get("use_call_history", False))
        )

        self.qsy_on_change.setChecked(bool(self.preference.get("sandpqsy", False)))
        self.sp_on_freq_change.setChecked(
            bool(self.preference.get("run_to_sp_on_qsy", False))
        )

        self.edit_rst.setChecked(bool(self.preference.get("edit_rst", False)))

        self.use_esm.setChecked(bool(self.preference.get("use_esm", False)))

        value = self.preference.get("esm_agn", "DISABLED")
        index = self.esm_agn.findText(value)
        if index != -1:
            self.esm_agn.setCurrentIndex(index)

        value = self.preference.get("esm_cq", "DISABLED")
        index = self.esm_cq.findText(value)
        if index != -1:
            self.esm_cq.setCurrentIndex(index)

        value = self.preference.get("esm_exch", "DISABLED")
        index = self.esm_exch.findText(value)
        if index != -1:
            self.esm_exch.setCurrentIndex(index)

        value = self.preference.get("esm_hiscall", "DISABLED")
        index = self.esm_hiscall.findText(value)
        if index != -1:
            self.esm_hiscall.setCurrentIndex(index)

        value = self.preference.get("esm_mycall", "DISABLED")
        index = self.esm_mycall.findText(value)
        if index != -1:
            self.esm_mycall.setCurrentIndex(index)

        value = self.preference.get("esm_qrz", "DISABLED")
        index = self.esm_qrz.findText(value)
        if index != -1:
            self.esm_qrz.setCurrentIndex(index)

        value = self.preference.get("esm_qsob4", "DISABLED")
        index = self.esm_qsob4.findText(value)
        if index != -1:
            self.esm_qsob4.setCurrentIndex(index)

        self.esm_send_corrected_call.setChecked(
            bool(self.preference.get("esm_send_corrected_call", False))
        )

        self.useqrz_radioButton.setChecked(bool(self.preference.get("useqrz")))
        self.usehamqth_radioButton.setChecked(bool(self.preference.get("usehamqth")))
        self.lookup_user_name_field.setText(
            str(self.preference.get("lookupusername", ""))
        )
        self.lookup_password_field.setText(
            str(self.preference.get("lookuppassword", ""))
        )
        self.cwpaddinglength_field.setValue(self.preference.get("cwpaddinglength", 3))
        self.cwstepping_field.setValue(self.preference.get("cwstepping", 1))
        self.cwsentrst_599.setChecked(self.preference.get("cwsentrst", "599") == "599")
        self.cwsentrst_5nn.setChecked(self.preference.get("cwsentrst", "599") == "5NN")
        self.cwsentrst_enn.setChecked(self.preference.get("cwsentrst", "599") == "ENN")
        self.cwpaddingchar_0.setChecked(
            self.preference.get("cwpaddingchar", "T") == "0"
        )
        self.cwpaddingchar_o.setChecked(
            self.preference.get("cwpaddingchar", "T") == "O"
        )
        self.cwpaddingchar_t.setChecked(
            self.preference.get("cwpaddingchar", "T") == "T"
        )
        self.cwserial_0_as_0.setChecked(self.preference.get("cwserial_0", "0") == "0")
        self.cwserial_0_as_o.setChecked(self.preference.get("cwserial_0", "0") == "O")
        self.cwserial_0_as_t.setChecked(self.preference.get("cwserial_0", "0") == "T")
        self.cwserial_1_as_1.setChecked(self.preference.get("cwserial_1", "1") == "1")
        self.cwserial_1_as_a.setChecked(self.preference.get("cwserial_1", "1") == "A")
        self.cwserial_9_as_9.setChecked(self.preference.get("cwserial_9", "9") == "9")
        self.cwserial_9_as_n.setChecked(self.preference.get("cwserial_9", "9") == "N")

        self.connect_to_server.setChecked(bool(self.preference.get("useserver", False)))
        self.be_the_master.setChecked(bool(self.preference.get("im_the_master", False)))
        self.multicast_group.setText(str(self.preference.get("multicast_group", "")))
        self.multicast_port.setText(str(self.preference.get("multicast_port", "")))
        self.interface_ip.setText(str(self.preference.get("interface_ip", "")))

        self.send_n1mm_packets.setChecked(
            bool(self.preference.get("send_n1mm_packets"))
        )
        self.n1mm_station_name.setText(
            str(self.preference.get("n1mm_station_name", ""))
        )
        self.n1mm_operator.setText(str(self.preference.get("n1mm_operator", "")))
        self.n1mm_radioport.setText(str(self.preference.get("n1mm_radioport", "")))
        self.n1mm_contactport.setText(str(self.preference.get("n1mm_contactport", "")))
        self.n1mm_lookupport.setText(str(self.preference.get("n1mm_lookupport", "")))
        self.n1mm_scoreport.setText(str(self.preference.get("n1mm_scoreport", "")))
        self.send_n1mm_radio.setChecked(bool(self.preference.get("send_n1mm_radio")))
        self.send_n1mm_contact.setChecked(
            bool(self.preference.get("send_n1mm_contact"))
        )
        self.send_n1mm_lookup.setChecked(bool(self.preference.get("send_n1mm_lookup")))
        self.send_n1mm_score.setChecked(bool(self.preference.get("send_n1mm_score")))

        self.activate_160m.setChecked(bool("160m" in self.preference.get("bands", [])))
        self.activate_80m.setChecked(bool("80m" in self.preference.get("bands", [])))
        self.activate_60m.setChecked(bool("60m" in self.preference.get("bands", [])))
        self.activate_40m.setChecked(bool("40m" in self.preference.get("bands", [])))
        self.activate_30m.setChecked(bool("30m" in self.preference.get("bands", [])))
        self.activate_20m.setChecked(bool("20m" in self.preference.get("bands", [])))
        self.activate_17m.setChecked(bool("17m" in self.preference.get("bands", [])))
        self.activate_15m.setChecked(bool("15m" in self.preference.get("bands", [])))
        self.activate_12m.setChecked(bool("12m" in self.preference.get("bands", [])))
        self.activate_10m.setChecked(bool("10m" in self.preference.get("bands", [])))
        self.activate_6m.setChecked(bool("6m" in self.preference.get("bands", [])))
        self.activate_4m.setChecked(bool("4m" in self.preference.get("bands", [])))
        self.activate_2m.setChecked(bool("2m" in self.preference.get("bands", [])))
        self.activate_1dot25.setChecked(
            bool("1.25m" in self.preference.get("bands", []))
        )
        self.activate_70cm.setChecked(bool("70cm" in self.preference.get("bands", [])))
        self.activate_33cm.setChecked(bool("33cm" in self.preference.get("bands", [])))
        self.activate_23cm.setChecked(bool("23cm" in self.preference.get("bands", [])))
        self.activate_6cm.setChecked(bool("6cm" in self.preference.get("bands", [])))
        self.activate_3cm.setChecked(bool("3cm" in self.preference.get("bands", [])))

        for code, name in available_languages():
            self.language.addItem(name, code)
        value = self.preference.get("language", "en_US")
        index = self.language.findData(value)
        if index != -1:
            self.language.setCurrentIndex(index)

        self._load_instance_pages()

    def _load_instance_pages(self):
        for key, entry in self.preference.get(SECTION_RADIOS, {}).items():
            self._append_radio_page(key, entry)
        for key, entry in self.preference.get(SECTION_ROTATORS, {}).items():
            self._append_rotator_page(key, entry)
        for key, entry in self.preference.get(SECTION_CLUSTERS, {}).items():
            self._append_cluster_page(key, entry)

    def _refresh_remove_buttons(self, pages):
        removable = len(pages) > 1
        for page in pages:
            page.set_removable(removable)

    def _append_radio_page(self, key, entry, focus=False):
        page = RadioSettingsPage(
            self._output_devices,
            self._input_devices,
            parent=self.radio_list_widget,
        )
        page.load(key, entry)
        page.remove_requested.connect(self._remove_radio_page)
        self.radio_pages.append(page)
        self.radio_list_layout.addWidget(page)
        self._refresh_remove_buttons(self.radio_pages)
        if focus:
            page.focus_name()
            self.radio_scrollarea.ensureWidgetVisible(page)
        return page

    def _append_rotator_page(self, key, entry, focus=False):
        page = RotatorSettingsPage(parent=self.rotator_list_widget)
        page.load(key, entry)
        page.remove_requested.connect(self._remove_rotator_page)
        self.rotator_pages.append(page)
        self.rotator_list_layout.addWidget(page)
        self._refresh_remove_buttons(self.rotator_pages)
        if focus:
            page.focus_name()
            self.rotator_scrollarea.ensureWidgetVisible(page)
        return page

    def _append_cluster_page(self, key, entry, focus=False):
        page = ClusterSettingsPage(parent=self.cluster_list_widget)
        page.load(key, entry)
        page.remove_requested.connect(self._remove_cluster_page)
        self.cluster_pages.append(page)
        self.cluster_list_layout.addWidget(page)
        self._refresh_remove_buttons(self.cluster_pages)
        if focus:
            page.focus_name()
            self.cluster_scrollarea.ensureWidgetVisible(page)
        return page

    @staticmethod
    def _next_default_name(pages, prefix):
        names = {page.display_name().casefold() for page in pages}
        index = 1
        while f"{prefix} {index}".casefold() in names:
            index += 1
        return f"{prefix} {index}"

    def _add_radio(self):
        name = self._next_default_name(self.radio_pages, "Radio")
        keys = {page.key for page in self.radio_pages}
        key = unique_key(keys, "radio")
        self._append_radio_page(key, default_radio_entry(name), focus=True)

    def _add_rotator(self):
        name = self._next_default_name(self.rotator_pages, "Rotator")
        keys = {page.key for page in self.rotator_pages}
        key = unique_key(keys, "rotator")
        self._append_rotator_page(key, default_rotator_entry(name), focus=True)

    def _add_cluster(self):
        name = self._next_default_name(self.cluster_pages, "Cluster")
        keys = {page.key for page in self.cluster_pages}
        key = unique_key(keys, "cluster")
        self._append_cluster_page(key, default_cluster_entry(name), focus=True)

    def _remove_page(self, pages, layout, page):
        if len(pages) <= 1 or page not in pages:
            return
        pages.remove(page)
        layout.removeWidget(page)
        page.setParent(None)
        page.deleteLater()
        self._refresh_remove_buttons(pages)

    def _remove_radio_page(self, page):
        self._remove_page(self.radio_pages, self.radio_list_layout, page)

    def _remove_rotator_page(self, page):
        self._remove_page(self.rotator_pages, self.rotator_list_layout, page)

    def _remove_cluster_page(self, page):
        self._remove_page(self.cluster_pages, self.cluster_list_layout, page)

    def _validation_error(self):
        sections = (
            (self.radio_pages, "Radio", self.radio_tab, self.radio_scrollarea),
            (
                self.rotator_pages,
                "Rotator",
                self.rotator_tab,
                self.rotator_scrollarea,
            ),
            (
                self.cluster_pages,
                "Cluster",
                self.cluster_tab,
                self.cluster_scrollarea,
            ),
        )
        for pages, label, tab, scroll_area in sections:
            seen = set()
            for page in pages:
                name = page.display_name()
                if not name:
                    return (
                        page,
                        tab,
                        scroll_area,
                        f"{label} names must not be empty.",
                    )
                folded = name.casefold()
                if folded in seen:
                    return (
                        page,
                        tab,
                        scroll_area,
                        f"{label} names must be unique: {name!r}.",
                    )
                seen.add(folded)
        return None

    def _on_accept(self):
        if self.save_changes():
            self.accept()

    def save_changes(self):
        """
        Write preferences to json file.
        """
        error = self._validation_error()
        if error is not None:
            page, tab, scroll_area, message = error
            self.tabWidget.setCurrentWidget(tab)
            scroll_area.ensureWidgetVisible(page)
            page.focus_name()
            QtWidgets.QMessageBox.warning(self, "Configuration Settings", message)
            return False
        self.preference[SECTION_RADIOS] = {
            page.key: page.to_dict() for page in self.radio_pages
        }
        self.preference[SECTION_ROTATORS] = {
            page.key: page.to_dict() for page in self.rotator_pages
        }
        self.preference[SECTION_CLUSTERS] = {
            page.key: page.to_dict() for page in self.cluster_pages
        }
        normalize_preferences(self.preference)
        self.preference["useserver"] = self.connect_to_server.isChecked()
        self.preference["im_the_master"] = self.be_the_master.isChecked()
        self.preference["send_rtc_scores"] = self.send_rtc_scores.isChecked()
        self.preference["rtc_url"] = self.rtc_url.currentText()
        self.preference["rtc_user"] = self.rtc_user.text()
        self.preference["rtc_pass"] = self.rtc_pass.text()
        try:
            self.preference["rtc_interval"] = int(self.rtc_interval.text())
        except ValueError:
            self.preference["rtc_interval"] = 2

        try:
            self.preference["auto_cq_interval"] = int(self.auto_cq_delay.text())
        except ValueError:
            self.preference["auto_cq_interval"] = 15

        self.auto_cq_delay.setText(str(self.preference.get("auto_cq_interval", "15")))

        self.preference["use_call_history"] = self.use_call_history.isChecked()

        self.preference["sandpqsy"] = self.qsy_on_change.isChecked()
        self.preference["run_to_sp_on_qsy"] = self.sp_on_freq_change.isChecked()

        self.preference["edit_rst"] = self.edit_rst.isChecked()

        self.preference["use_esm"] = self.use_esm.isChecked()
        self.preference["esm_cq"] = self.esm_cq.currentText()
        self.preference["esm_agn"] = self.esm_agn.currentText()
        self.preference["esm_exch"] = self.esm_exch.currentText()
        self.preference["esm_hiscall"] = self.esm_hiscall.currentText()
        self.preference["esm_mycall"] = self.esm_mycall.currentText()
        self.preference["esm_qrz"] = self.esm_qrz.currentText()
        self.preference["esm_qsob4"] = self.esm_qsob4.currentText()
        self.preference["esm_send_corrected_call"] = (
            self.esm_send_corrected_call.isChecked()
        )

        self.preference["useqrz"] = self.useqrz_radioButton.isChecked()
        # self.preference["usehamdb"] = self.usehamdb_radioButton.isChecked()
        self.preference["usehamqth"] = self.usehamqth_radioButton.isChecked()
        self.preference["lookupusername"] = self.lookup_user_name_field.text()
        self.preference["lookuppassword"] = self.lookup_password_field.text()
        cwpaddingchar_button = self.cwpaddingchar_group.checkedButton()
        self.preference["cwpaddingchar"] = (
            cwpaddingchar_button.text() if cwpaddingchar_button else "0"
        )
        self.preference["cwpaddinglength"] = self.cwpaddinglength_field.value()
        self.preference["cwstepping"] = self.cwstepping_field.value()
        cwsentrst_button = self.cwsentrst_group.checkedButton()
        self.preference["cwsentrst"] = (
            cwsentrst_button.text() if cwsentrst_button else "5NN"
        )
        cwserial_1_button = self.cwserial_1_group.checkedButton()
        self.preference["cwserial_1"] = (
            cwserial_1_button.text() if cwserial_1_button else "1"
        )
        cwserial_9_button = self.cwserial_9_group.checkedButton()
        self.preference["cwserial_9"] = (
            cwserial_9_button.text() if cwserial_9_button else "9"
        )
        cwserial_0_button = self.cwserial_0_group.checkedButton()
        self.preference["cwserial_0"] = (
            cwserial_0_button.text() if cwserial_0_button else "0"
        )

        self.preference["useserver"] = self.connect_to_server.isChecked()
        self.preference["im_the_master"] = self.be_the_master.isChecked()
        self.preference["multicast_group"] = self.multicast_group.text()
        self.preference["multicast_port"] = self.multicast_port.text()
        self.preference["interface_ip"] = self.interface_ip.text()

        self.preference["send_n1mm_packets"] = self.send_n1mm_packets.isChecked()

        self.preference["send_n1mm_radio"] = self.send_n1mm_radio.isChecked()
        self.preference["send_n1mm_contact"] = self.send_n1mm_contact.isChecked()
        self.preference["send_n1mm_lookup"] = self.send_n1mm_lookup.isChecked()
        self.preference["send_n1mm_score"] = self.send_n1mm_score.isChecked()

        self.preference["n1mm_station_name"] = self.n1mm_station_name.text()
        self.preference["n1mm_operator"] = self.n1mm_operator.text()
        # self.preference["n1mm_ip"] = self.n1mm_ip.text()
        self.preference["n1mm_radioport"] = self.n1mm_radioport.text()
        self.preference["n1mm_contactport"] = self.n1mm_contactport.text()
        self.preference["n1mm_lookupport"] = self.n1mm_lookupport.text()
        self.preference["n1mm_scoreport"] = self.n1mm_scoreport.text()
        bandlist = []
        if self.activate_160m.isChecked():
            bandlist.append("160m")
        if self.activate_80m.isChecked():
            bandlist.append("80m")
        if self.activate_60m.isChecked():
            bandlist.append("60m")
        if self.activate_40m.isChecked():
            bandlist.append("40m")
        if self.activate_30m.isChecked():
            bandlist.append("30m")
        if self.activate_20m.isChecked():
            bandlist.append("20m")
        if self.activate_17m.isChecked():
            bandlist.append("17m")
        if self.activate_15m.isChecked():
            bandlist.append("15m")
        if self.activate_12m.isChecked():
            bandlist.append("12m")
        if self.activate_10m.isChecked():
            bandlist.append("10m")
        if self.activate_6m.isChecked():
            bandlist.append("6m")
        if self.activate_4m.isChecked():
            bandlist.append("4m")
        if self.activate_2m.isChecked():
            bandlist.append("2m")
        if self.activate_1dot25.isChecked():
            bandlist.append("1.25m")
        if self.activate_70cm.isChecked():
            bandlist.append("70cm")
        if self.activate_33cm.isChecked():
            bandlist.append("33cm")
        if self.activate_23cm.isChecked():
            bandlist.append("23cm")
        if self.activate_6cm.isChecked():
            bandlist.append("6cm")
        if self.activate_3cm.isChecked():
            bandlist.append("3cm")
        self.preference["bands"] = bandlist
        self.preference["language"] = self.language.currentData()
        Preferences.save()
        return True
