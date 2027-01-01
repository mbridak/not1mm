"""The log entry controller and its seams to the rest of the application.

This module is the home for the log entry's state and behavior.  Entry
behavior moves here in small vertical slices so the main window stays usable
after each one.
"""

from __future__ import annotations

import datetime
import logging
import socket
import time
import uuid
from dataclasses import replace

from PyQt6 import QtCore, QtWidgets

from not1mm import fsutils
from not1mm.lib import catppuccin
from not1mm.lib import contact_info
from not1mm.lib.band_mode_selector import BandModeSelector
from not1mm.lib.band_modes import DEFAULT_BANDS, build_band_mode_columns
from not1mm.lib.fields import Fields
from not1mm.lib.i18n import load_ui, retranslate_widget
from not1mm.lib.ham_utility import (
    calculate_wpx_prefix,
    fakefreq,
    get_logged_band,
    getband,
    reciprocal,
)
from not1mm.lib.modes import adif_mode_pair, normalize_mode
from not1mm.lib.preferences import Preferences, resolve_rotator_key
from not1mm.voice_keying import has_output_device

logger = logging.getLogger(__name__)


class EntryView:
    """Adapter for the widgets belonging to one log entry.

    Initially the source is the main window with the widgets loaded from
    ``main.ui``; later it is the log entry window with the widgets loaded from
    ``logentry.ui``.
    """

    def __init__(self, source):
        object.__setattr__(self, "_source", source)

    def __getattr__(self, name: str):
        source = self.__dict__.get("_source")
        if source is None:
            raise AttributeError(name)
        return getattr(source, name)

    def __setattr__(self, name: str, value) -> None:
        if name.startswith("_"):
            object.__setattr__(self, name, value)
            return
        setattr(self.__dict__["_source"], name, value)


class LogEntry(QtCore.QObject):
    """State and behavior for one log entry window."""

    def __init__(self, host, pref=None, parent=None):
        super().__init__(parent)
        self.host = host
        self._pref = pref
        self._view: EntryView | None = None

        self.contact = {}
        self.previous_contact = {}
        self.current_sn = None
        # Callsign that was last sent via the ESM "His Call" macro in Run mode,
        # used to detect a busted-call correction so it can be resent ahead of
        # the QRZ/TU macro. See process_esm() in the contest plugins.
        self.esm_call_sent = ""
        self.esm_dict: dict = {}
        self.sandpfreq = 0
        self.current_widget_object = None
        self._contact_info = None
        self._entry_prefill = ({}, frozenset())

        self.run_state = bool(self.pref.get("run_state", False))
        self.auto_cq = False
        now = datetime.datetime.now(tz=datetime.UTC)
        self.auto_cq_then = now
        self.auto_cq_time = now
        self.auto_cq_delay = self._auto_cq_delay_from_pref()
        self.cw_entry_visible = False
        self.last_focus = None
        self.oldtext = ""
        self.band_mode_columns: tuple = ()
        self._band_indicator_band = ""
        self.next_field = None
        self.tab_next: dict = {}

    @property
    def pref(self):
        """The preferences mapping, normally owned by the host."""
        if self._pref is not None:
            return self._pref
        host_pref = getattr(self.host, "pref", None)
        if host_pref is not None:
            return host_pref
        fallback = self.__dict__.get("_pref_fallback")
        if fallback is None:
            fallback = {}
            self.__dict__["_pref_fallback"] = fallback
        return fallback

    @property
    def view(self):
        """The bound widget view, or None before binding."""
        return self._view

    def bind_view(self, view):
        """Attach the widget view this entry drives."""
        self._view = view
        return view

    def build_fields(self):
        """Build this entry's callsign and exchange boxes into the view."""
        view = self.view
        if view is None:
            raise RuntimeError("LogEntry has no bound view")
        self.fields = Fields(view.horizontalLayout, view.CallSignTextFrame)
        self._sync_callsign_widgets()
        self.next_field = self.fields.last_edit()
        return self.fields

    def __getattr__(self, name: str):
        view = self.__dict__.get("_view")
        if view is not None:
            try:
                return getattr(view, name)
            except AttributeError:
                pass
        raise AttributeError(
            f"{type(self).__name__!r} object has no attribute {name!r}"
        )

    def current_vfo(self):
        """Return the VFO this entry is currently operating on.

        The entry does not own radio/VFO selection yet; this seam delegates to
        the host's active VFO until the entry has its own VFO binding.
        """
        host = self.host
        getter = getattr(host, "_active_vfo", None)
        if callable(getter):
            return getter()
        radio = getattr(host, "rig_control", None)
        if radio is not None:
            return getattr(radio, "active_vfo", None)
        return getattr(host, "active_vfo", None)

    def current_rotator_key(self) -> str:
        """Return the configured key of the rotator this entry drives.

        The rotator selection is still global in the rotator window; the seam
        will later resolve through this entry's own rotator target.
        """
        host = self.host
        getter = getattr(host, "_current_rotator_key", None)
        if callable(getter):
            return getter()
        rotator_window = getattr(host, "rotator_window", None)
        selected = getattr(rotator_window, "selected_key", None)
        pref = getattr(host, "pref", None) or {}
        return resolve_rotator_key(pref, selected)

    def current_rotator_target(self):
        """Return the rotator target this entry drives.

        For now this is the selected rotator key; later it can become a
        rotator binding or worker handle.
        """
        return self.current_rotator_key()

    def request_rotator_azimuth(self, azimuth: float) -> None:
        """Point the entry's current rotator at *azimuth*."""
        host = self.host
        request = getattr(host, "_request_rotator_azimuth", None)
        if callable(request):
            request(azimuth)
            return
        window = getattr(host, "rotator_window", None)
        if window is not None:
            window.set_requested_azimuth(azimuth)

    # -- entry fields -------------------------------------------------------

    def _sync_callsign_widgets(self) -> None:
        """Point the window and the .ui form at the callsign Fields built.

        load_ui() keeps the generated form so retranslateUi() can re-apply the
        language; its callsign entries still reference the deleted placeholder,
        so they have to be replaced or a language switch would touch dead
        objects.
        """
        self.callsign = self.fields.callsign
        view = self.view
        if view is None:
            return
        view.CallSignTextFrame = self.fields.callsign_frame
        view.CallSignTextLabel = self.fields.callsign_label
        view.CallSignText = self.callsign
        ui = getattr(view, "_ui", None)
        if ui is not None:
            ui.CallSignTextFrame = self.fields.callsign_frame
            ui.CallSignTextLabel = self.fields.callsign_label
            ui.CallSignText = self.callsign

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

    def wire_callsign(self) -> None:
        """Connect the callsign widget and install the host event filter."""
        edit = self.callsign
        edit.textEdited.connect(self.callsign_changed)
        edit.returnPressed.connect(self.check_esm_with_enter)
        edit.cursorPositionChanged.connect(self.check_esm)
        if isinstance(self.host, QtCore.QObject):
            edit.installEventFilter(self.host)

    def wire_fields(self) -> None:
        """Connect the current exchange boxes to the entry handlers."""
        for field in self.fields:
            edit = field.edit
            edit.returnPressed.connect(self.check_esm_with_enter)
            edit.cursorPositionChanged.connect(self.check_esm)
            edit.textEdited.connect(self.entry_field_changed)
            if isinstance(self.host, QtCore.QObject):
                edit.installEventFilter(self.host)
        self._install_log_entry_context_menu()

    def _install_log_entry_context_menu(self) -> None:
        host = self.host
        view = self.view
        widgets = [
            view if isinstance(view, QtWidgets.QWidget) else None,
            getattr(view, "dockWidgetContents", None),
            host if isinstance(host, QtWidgets.QWidget) else None,
            getattr(host, "centralwidget", None),
            self.callsign,
            *self.extra_edits(),
        ]
        callback = getattr(host, "_log_entry_context_menu_requested", None)
        if not callable(callback):
            return
        for widget in widgets:
            if widget is None:
                continue
            widget.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
            try:
                widget.customContextMenuRequested.disconnect(callback)
            except (TypeError, RuntimeError):
                ...
            widget.customContextMenuRequested.connect(callback)

    def after_fields_rebuilt(self) -> None:
        """Finish a rebuild: rewire, and re-apply what lives outside the row."""
        self._sync_callsign_widgets()
        self.wire_fields()
        self.current_widget_object = None
        app = QtWidgets.QApplication.instance()
        self.current_widget_object = app.focusObject() if app is not None else None
        palette = getattr(self.host, "current_palette", None)
        if palette is not None:
            self.fields.apply_palette(palette)

    def set_rst(self, text: str) -> None:
        """Put *text* in each report box this contest actually shows."""
        for edit in self.fields.report_edits():
            edit.setText(text)

    def entry_focus_in(self, obj, event) -> None:
        """Settle an entry field the operator has just TABbed into."""
        if event.reason() in (
            QtCore.Qt.FocusReason.TabFocusReason,
            QtCore.Qt.FocusReason.BacktabFocusReason,
        ):
            QtCore.QTimer.singleShot(0, lambda: self.settle_tab_focus(obj))

    def settle_tab_focus(self, obj) -> None:
        """Put the cursor at the end of the field TAB has just moved into."""
        obj.deselect()
        obj.end(False)
        if obj in self.fields.report_edits():
            self.highlight_599(obj)

    def highlight_599(self, field) -> None:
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

    def space_in_entry(self, obj) -> bool:
        """Handle a SPACE typed in an entry field."""
        host = self.host
        if obj is None:
            focus = getattr(host, "focusWidget", None)
            obj = focus() if callable(focus) else None
        if obj == self.callsign:
            self.callsign_command()
            return True
        field = self.fields.field_for_edit(obj)
        if field is None:
            return False
        contest = getattr(host, "contest", None)
        keeps = getattr(contest, "SpaceKeepsFocus", ())
        if field.name in keeps or not field.spec.space_advances:
            return False
        tab_next = self.__dict__.get("tab_next") or {}
        next_tab = tab_next.get(obj) or self.fields.last_edit()
        next_tab.setFocus()
        next_tab.deselect()
        next_tab.end(False)
        return True

    # -- callsign, lookup and contact status -------------------------------

    def _radio_state(self):
        vfo = self.current_vfo()
        if vfo is not None:
            return vfo
        return getattr(self.host, "radio_state", {}) or {}

    def get_sn(self) -> None:
        """Generate a serial number."""
        host = self.host
        if (
            self.pref.get("useserver", False) is True
            and host.contest_settings.get("OperatorCategory", "") in ("MULTI-OP")
            and host.contest_settings.get("TransmitterCategory", "")
            not in ("ONE", "SWL")
        ):
            if self.current_sn is None:
                self.current_sn = "REQUESTED"
                cmd = {}
                cmd["cmd"] = "GET_SN"
                cmd["Operator"] = self.pref.get("current_op", "")
                cmd["NetBiosName"] = socket.gethostname()
                try:
                    host.server_channel.send_as_json(cmd)
                except OSError as err:
                    logger.warning("%s", err)
        else:
            result = host.database.get_serial()
            self.current_sn = str(result.get("serial_nr", "1"))
            if self.current_sn == "None":
                self.current_sn = "1"

    def check_esm_with_enter(self) -> None:
        """Check for ESM, otherwise save contact."""
        host = self.host
        if host.use_esm and getattr(host.contest, "UsesESM", False):
            host.contest.process_esm(self, with_enter=True)
        else:
            self.save_contact()

    def check_esm(self) -> None:
        """Check for ESM."""
        host = self.host
        if host.use_esm and getattr(host.contest, "UsesESM", False):
            host.contest.process_esm(self)

    def entry_field_changed(self) -> None:
        """Update the live contact status after an exchange box changes."""
        self._refresh_live_contact_status()

    def callsign_changed(self) -> None:
        """Called when text in the callsign field has changed."""
        host = self.host
        if self.auto_cq is True:
            host.stop_cw()
            voice = getattr(host, "voice_process", None)
            if voice is not None:
                voice.stop_voice()
        self.get_sn()
        if self.pref.get("sandpqsy") is True and self.radioButton_sp.isChecked():
            self.sandpfreq = int(self._radio_state().get("vfoa", 0))
        text = self.callsign.text()
        text = text.upper()
        position = self.callsign.cursorPosition()
        stripped_text = text.strip().replace(" ", "")
        self.callsign.setText(stripped_text)
        self.callsign.setCursorPosition(position)

        cmd = {}
        cmd["cmd"] = "CALLCHANGED"
        cmd["call"] = stripped_text
        for window_name in ("bandmap_window", "log_window", "check_window"):
            window = getattr(host, window_name, None)
            if window:
                window.msg_from_main(cmd)
        if stripped_text:
            self.check_callsign(stripped_text)
        else:
            self._refresh_live_contact_status()

    def callsign_command(self) -> None:
        """Run the callsign that was just typed, ended by a SPACE."""
        import not1mm.actions

        host = self.host
        stripped_text = self.callsign.text().upper().strip()
        if not stripped_text and self.grab_spot():
            stripped_text = self.callsign.text().upper().strip()
        if stripped_text in ["CW", "RTTY", "SSB", "FM", "AM", "LSB", "USB"]:
            host.change_mode(stripped_text)
            return
        if stripped_text == "OPON":
            not1mm.actions.OPON(host, self)
            self.clearinputs()
            return
        if stripped_text == "ROVE":
            host.get_rover()
            self.clearinputs()
            return
        if stripped_text == "HELP":
            host.show_help_dialog()
            self.clearinputs()
            return
        if host.is_floatable(stripped_text):
            host.change_freq(stripped_text)
            self.clearinputs()
            return
        next_field = self.next_field or self.fields.last_edit()
        next_field.setFocus()

    def callsign_commit(self) -> None:
        """Look up the call the operator has left behind in the callsign box."""
        host = self.host
        text = self.callsign.text().upper()
        if not text:
            return
        cmd = {}
        cmd["cmd"] = "LOOKUP_CALL"
        cmd["call"] = text
        if host.lookup_service:
            host.lookup_service.msg_from_main(cmd)

    def grab_spot(self) -> bool:
        """Put the call of the spot near the VFO in the empty callsign field."""
        host = self.host
        if host.spot_near and host.spot_near != "CQ" and not self.callsign.text():
            cmd = {}
            cmd["cmd"] = "CHANGECALL"
            cmd["call"] = host.spot_near
            host.dockwidget_message(cmd)
            return True
        return False

    @property
    def is_dupe(self) -> bool:
        """Whether the call in the entry window is a dupe right now."""
        info = getattr(self, "_contact_info", None)
        return bool(info.is_dupe) if info is not None else False

    def set_dupe_indicator(self, text: str, stylesheet: str = "") -> None:
        """Show the dupe/invalid/mult status."""
        self.dupe_indicator.setText(text)
        self.dupe_indicator.setStyleSheet(stylesheet)
        self.callsign.setStyleSheet(stylesheet)

    def _show_contact_status(self, info) -> None:
        """Paint the status in priority order: invalid, dupe, new mult, blank."""
        colors = getattr(self.host, "spot_colors", None)
        if info is None or colors is None:
            self.set_dupe_indicator("")
            return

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
        host = self.host
        empty = getattr(getattr(host, "database", None), "empty_contact", None)
        snapshot = dict(empty) if isinstance(empty, dict) else {}
        radio = self._radio_state()
        try:
            vfo = float(radio.get("vfoa", 0.0) or 0.0)
        except (TypeError, ValueError):
            vfo = 0.0
        freq = round(vfo / 1000, 2)
        station = getattr(host, "station", None) or {}
        pref = self.pref or {}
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
                "RoverLocation": getattr(host, "RoverLocation", "") or "",
            }
        )
        contest = getattr(host, "contest", None)
        if contest is None:
            contact_info.fill_country_facts(host, callsign, snapshot, "CQ")
            return snapshot
        snapshot["ContestName"] = contest.cabrillo_name
        contact_info.fill_country_facts(host, callsign, snapshot, contest.ZoneType)
        contest.set_contact_vars(snapshot, self)
        contest.fill_fixed_sent_exchange(snapshot, self)
        contest.prepare_contact(snapshot, self)
        return snapshot

    def _live_contact_info(self, callsign: str) -> contact_info.ContactInfo:
        """ContactInfo built from the current callsign and exchange boxes."""
        snapshot = self._entry_contact_snapshot(callsign)
        host = self.host
        return contact_info.build(
            host,
            host.contest,
            callsign,
            contact=snapshot,
            entry=self,
        )

    def _refresh_live_contact_status(self) -> None:
        """Recompute the contact status after an exchange-box keystroke."""
        callsign = self.callsign.text().strip()
        if not callsign:
            self._contact_info = None
            self._entry_prefill = ({}, frozenset())
            history = getattr(self, "history_info", None)
            if history is not None:
                history.setText("")
            fields = self.__dict__.get("fields")
            set_info = getattr(fields, "set_callsign_info", None)
            if callable(set_info):
                set_info("", "")
            self._show_contact_status(None)
            return
        self._contact_info = self._live_contact_info(callsign)
        self._show_contact_status(self._contact_info)

    def check_callsign(self, callsign: str) -> None:
        """Check callsign as it's being entered in the big_cty index."""
        host = self.host
        radio = self._radio_state()
        logged_band = radio.get("logged_band")
        if logged_band is None:
            logged_band = get_logged_band(str(radio.get("vfoa", 0.0)))
        band = float(logged_band)
        mode = radio.get("mode", "")
        (
            prefill,
            mismatched,
            history_line,
            operator_name,
            operator_location,
        ) = contact_info.recall_prefill_details(
            host,
            host.contest,
            callsign,
            band=band,
            mode=mode,
            entry=self,
        )
        self._entry_prefill = (prefill, mismatched)
        self.fields.apply_prefill(prefill, mismatched)
        info = self._live_contact_info(callsign)
        info = replace(
            info,
            history_line=history_line,
            operator_name=operator_name,
            operator_location=operator_location,
        )
        self._contact_info = info
        history = getattr(self, "history_info", None)
        if history is not None:
            history.setText(info.history_line)
        fields = self.__dict__.get("fields")
        set_info = getattr(fields, "set_callsign_info", None)
        if callable(set_info):
            set_info(info.operator_name, info.operator_location)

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
            host.dxcc_window or host.zone_window or host.multiplier_window
        ) and host.contest is not None:
            mults = {}
            for (slot, _name, _key, _per), mult in zip(
                host.contest.multiplier_slots(), info.mults
            ):
                mults[str(slot)] = "" if mult.value is None else str(mult.value)
            cmd = {
                "cmd": "SCROLLTOMULT",
                "mults": mults,
                "dxcc": "" if info.prefix is None else str(info.prefix),
                "cq": "" if info.cq_zone is None else str(info.cq_zone),
                "itu": "" if info.itu_zone is None else str(info.itu_zone),
            }
            if host.dxcc_window:
                host.dxcc_window.msg_from_main(cmd)
            if host.zone_window:
                host.zone_window.msg_from_main(cmd)
            if host.multiplier_window:
                host.multiplier_window.msg_from_main(cmd)

        if info.beam is not None and info.distance is not None:
            self.heading_distance.setText(
                f"Regional Hdg {info.beam}° LP {reciprocal(info.beam)}° / "
                f"distance {int(info.distance * 0.621371)}mi {info.distance}km"
            )
            self.request_rotator_azimuth(float(info.beam))
        else:
            self.heading_distance.setText("")

        if (
            self.pref.get("useserver", False) is True
            and host.contest_settings.get("OperatorCategory", "") in ("MULTI-OP")
            and host.contest_settings.get("TransmitterCategory", "")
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
                host.server_channel.send_as_json(cmd)
            except OSError as err:
                logger.warning("%s", err)

        self._show_contact_status(info)

    # -- clearing and saving contacts --------------------------------------

    def clearinputs(self) -> None:
        """Clear the text input fields and focus the callsign field."""
        host = self.host
        self.contact = host.database.empty_contact.copy()
        self._contact_info = None
        self._entry_prefill = ({}, frozenset())
        self._show_contact_status(None)
        self.clear_status_text()
        fields = self.__dict__.get("fields")
        set_info = getattr(fields, "set_callsign_info", None)
        if callable(set_info):
            set_info("", "")

        if host.contest:
            mults = host.contest.show_mults()
            qsos = host.contest.show_qso()
            score = host.contest.calc_score()
            host.score.setText(f"{qsos} QSO, {mults} mult, score: {score}")
            if host.n1mm and host.n1mm.send_score_packets:
                host.n1mm.score_report["score"] = score
                host.n1mm.score_report["timestamp"] = datetime.datetime.now(
                    datetime.UTC
                ).isoformat(" ")[:19]
                host.n1mm.score_report["contest"] = host.contest.cabrillo_name
                host.n1mm.score_report["call"] = host.station.get("Call", "")
                host.n1mm.score_report["ops"] = self.pref.get("current_op", "")
                host.n1mm.score_report["class"] = {
                    "ops": host.contest_settings.get("OperatorCategory", ""),
                    "mode": host.contest_settings.get("ModeCategory", ""),
                    "power": host.contest_settings.get("PowerCategory", ""),
                    "bands": host.contest_settings.get("BandCategory", ""),
                    "transmitter": host.contest_settings.get("TransmitterCategory", ""),
                }
                host.update_n1mm_score()

            host.contest.reset_label(self)
            if host.contest.name not in (
                "ICWC Medium Speed Test",
                "RAEM",
                "QSO PARTY SN",
                "California QSO Party",
            ):
                match host.current_mode:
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
            else:
                self.set_rst("")
        self.callsign.clear()
        self.fields.clear_exchange()
        self.callsign.setFocus()
        cmd = {"cmd": "CALLCHANGED", "call": ""}
        for window_name in ("log_window", "bandmap_window", "check_window"):
            window = getattr(host, window_name, None)
            if window:
                window.msg_from_main(cmd)

    def save_contact(self) -> None:
        """Save contact to database."""
        host = self.host
        logger.debug("saving contact")
        if host.contest is None:
            host.show_message_box("You have no contest defined...")
            return
        if len(self.callsign.text()) < 3:
            return
        if not any(char.isdigit() for char in self.callsign.text()):
            return
        if not any(char.isalpha() for char in self.callsign.text()):
            return
        self.contact["TS"] = datetime.datetime.now(datetime.UTC).isoformat(" ")[:19]
        self.contact["Call"] = self.callsign.text()
        radio = self._radio_state()
        mode = normalize_mode(self.contact.get("Mode", ""))
        if mode not in ("FT8", "FT4", "PSK", "RTTY", "DIGI"):
            self.contact["Freq"] = round(float(radio.get("vfoa", 0.0)) / 1000, 2)
            self.contact["QSXFreq"] = round(float(radio.get("vfoa", 0.0)) / 1000, 2)
            mode = normalize_mode(radio.get("mode", ""))
        self.contact["Mode"] = mode
        self.contact["Freq"] = round(float(radio.get("vfoa", 0.0)) / 1000, 2)
        self.contact["QSXFreq"] = round(float(radio.get("vfoa", 0.0)) / 1000, 2)
        # The band is only set when the VFO changes, and clearinputs() resets it.
        # Keep one that is set: ft8_handler() takes it from the packet.
        if not float(self.contact.get("Band") or 0.0):
            logged_band = radio.get("logged_band")
            if logged_band is None:
                logged_band = get_logged_band(str(radio.get("vfoa", 0.0)))
            self.contact["Band"] = float(logged_band)
        # DXLOG.ContestName is the Cabrillo name; ContestInstance.ContestName
        # is the contest's basename (see not1mm.lib.contest.ContestBase).
        self.contact["ContestName"] = host.contest.cabrillo_name
        self.contact["ContestNR"] = self.pref.get("contest", "0")
        self.contact["StationPrefix"] = host.station.get("Call", "")
        self.contact["WPXPrefix"] = calculate_wpx_prefix(self.callsign.text())
        self.contact["IsRunQSO"] = self.run_state
        self.contact["Operator"] = self.pref.get("current_op", "")

        rover_location = getattr(host, "RoverLocation", "")
        if rover_location:
            self.contact["RoverLocation"] = rover_location
        else:
            self.contact["RoverLocation"] = host.station.get("RoverQTH", "").upper()

        self.contact["NetBiosName"] = socket.gethostname()
        self.contact["IsOriginal"] = 1
        self.contact["ID"] = uuid.uuid4().hex
        self.contact["Mode"] = normalize_mode(self.contact.get("Mode", ""))
        contact_info.fill_country_facts(
            host,
            self.contact["Call"],
            self.contact,
            host.contest.ZoneType,
        )
        host.contest.set_contact_vars(self.contact, self)
        host.contest.fill_fixed_sent_exchange(self.contact, self)
        host.contest.prepare_contact(self.contact, self)
        host.contest.before_log_contact(self.contact, self)
        info = contact_info.build(
            host,
            host.contest,
            self.contact["Call"],
            contact=self.contact,
            entry=self,
        )
        host.contest.mark_multipliers(self.contact, info)
        logger.debug("%s", f"{self.contact}")

        if host.n1mm:
            logger.debug("packets %s", f"{host.n1mm.send_contact_packets}")
            if host.n1mm.send_contact_packets:
                host.n1mm.contact_info["timestamp"] = self.contact["TS"]
                host.n1mm.score_report["timestamp"] = self.contact["TS"]
                host.n1mm.contact_info["oldcall"] = host.n1mm.contact_info["call"] = (
                    self.contact["Call"]
                )
                host.n1mm.contact_info["txfreq"] = host.n1mm.contact_info["rxfreq"] = (
                    host.n1mm.radio_info["Freq"]
                )
                host.n1mm.contact_info["mode"] = adif_mode_pair(self.contact["Mode"])[0]
                host.n1mm.contact_info["contestname"] = self.contact[
                    "ContestName"
                ].replace("-", "")
                host.n1mm.score_report["contest"] = self.contact["ContestName"].replace(
                    "-", ""
                )
                host.n1mm.contact_info["contestnr"] = self.contact["ContestNR"]
                host.n1mm.contact_info["stationprefix"] = self.contact["StationPrefix"]
                host.n1mm.contact_info["wpxprefix"] = self.contact["WPXPrefix"]
                host.n1mm.contact_info["continent"] = self.contact.get("Continent", "")
                host.n1mm.contact_info["countryprefix"] = self.contact.get(
                    "CountryPrefix", ""
                )
                host.n1mm.contact_info["IsRunQSO"] = self.contact["IsRunQSO"]
                host.n1mm.contact_info["operator"] = self.contact["Operator"]
                host.n1mm.score_report["call"] = self.contact["Operator"]
                host.n1mm.contact_info["mycall"] = self.contact["Operator"]
                host.n1mm.contact_info["StationName"] = host.n1mm.contact_info[
                    "NetBiosName"
                ] = self.contact["NetBiosName"]
                host.n1mm.contact_info["IsOriginal"] = self.contact["IsOriginal"]
                host.n1mm.contact_info["ID"] = self.contact["ID"]
                host.n1mm.contact_info["points"] = self.contact["Points"]
                host.n1mm.contact_info["snt"] = self.contact["SNT"]
                host.n1mm.contact_info["rcv"] = self.contact["RCV"]
                host.n1mm.contact_info["sntnr"] = self.contact["SentNr"]
                host.n1mm.contact_info["rcvnr"] = self.contact["NR"]
                host.n1mm.contact_info["ismultiplier1"] = self.contact.get(
                    "IsMultiplier1", 0
                )
                host.n1mm.contact_info["ismultiplier2"] = self.contact.get(
                    "IsMultiplier2", 0
                )
                host.n1mm.contact_info["ismultiplier3"] = self.contact.get(
                    "IsMultiplier3", 0
                )
                host.n1mm.contact_info["section"] = self.contact["Sect"]
                host.n1mm.contact_info["prec"] = self.contact["Prec"]
                host.n1mm.contact_info["ck"] = self.contact["CK"]
                host.n1mm.contact_info["zone"] = self.contact["ZN"]
                host.n1mm.contact_info["power"] = self.contact["Power"]
                if float(self.contact["Band"]) <= 3.5:
                    host.n1mm.contact_info["band"] = self.contact["Band"]
                else:
                    host.n1mm.contact_info["band"] = str(
                        int(float(self.contact["Band"]))
                    )
                logger.debug("%s", f"{host.n1mm.contact_info}")
                host.n1mm.send_contact_info()

        host.database.log_contact(self.contact)
        host.contest.after_log_contact(self.contact, self)
        host.spots.contact_logged(host.contest, self.contact)
        if not self.run_state:  # in S&P mode, put the contact into the bandmap
            host.mark_spot(comment=host.current_mode)

        # Copy the last contact so it can be sent to the cluster:
        self.previous_contact = dict(self.contact)
        self.current_sn = None
        if self.pref.get("useserver", False) is True:
            stale = datetime.datetime.now(tz=datetime.UTC) + datetime.timedelta(
                seconds=30
            )
            self.contact["cmd"] = "POST"
            self.contact["expire"] = stale.isoformat()
            host.server_commands.append(self.contact)
            try:
                host.server_channel.send_as_json(self.contact)
            except OSError as err:
                logger.warning("%s", err)
        self.clearinputs()
        host.update_rtc_xml()
        cmd = {"cmd": "UPDATELOG"}
        for window_name in (
            "log_window",
            "check_window",
            "statistics_window",
            "dxcc_window",
            "zone_window",
            "multiplier_window",
            "rate_window",
        ):
            window = getattr(host, window_name, None)
            if window:
                window.msg_from_main(cmd)

    # -- status and preference helpers -------------------------------------

    def set_heading_distance(self, text: str) -> None:
        self.heading_distance.setText(text)

    def clear_status_text(self) -> None:
        for name in ("heading_distance", "history_info", "dx_entity"):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.setText("")

    def set_call_history_visible(self, visible: bool) -> None:
        widget = getattr(self, "history_info", None)
        if widget is not None:
            widget.show() if visible else widget.hide()

    def update_esm_dict(self) -> None:
        """Map the global ESM preference to this entry's function keys."""
        fkeys = self.__dict__.get("fkey_widgets")
        if fkeys is None:
            fkeys = getattr(self.host, "fkey_widgets", {}) or {}
        self.esm_dict.clear()
        for name, pref_key in (
            ("CQ", "esm_cq"),
            ("EXCH", "esm_exch"),
            ("QRZ", "esm_qrz"),
            ("AGN", "esm_agn"),
            ("HISCALL", "esm_hiscall"),
            ("MYCALL", "esm_mycall"),
            ("QSOB4", "esm_qsob4"),
        ):
            self.esm_dict[name] = fkeys.get(self.pref.get(pref_key, "DISABLED"), None)

    def set_server_icon(self, visible: bool, pixmap=None) -> None:
        """Show/hide the server icon and optionally set its pixmap."""
        widget = getattr(self, "server_icon", None)
        if widget is None:
            return
        if pixmap is not None:
            widget.setPixmap(pixmap)
        widget.show() if visible else widget.hide()

    def set_server_icon_pixmap(self, pixmap) -> None:
        widget = getattr(self, "server_icon", None)
        if widget is not None:
            widget.setPixmap(pixmap)

    def shutdown(self) -> None:
        """Stop entry-owned periodic state during application shutdown."""
        self.stop_auto_cq()

    def _update_vfo_label(self, vfo) -> None:
        """Show radio name, VFO label, frequency in kHz and mode."""
        if vfo is None or vfo.freq <= 0:
            text = ""
        else:
            host = self.host
            parts = [
                host._radio_display_name(),
                str(vfo.label),
                f"{vfo.freq / 1000:.1f}",
            ]
            if vfo.mode:
                parts.append(str(vfo.mode))
            text = " · ".join(parts)
        self._vfo_label_text = text
        label = getattr(self, "vfo_label", None)
        if label is not None:
            label.setText(text)
            return
        self.refresh_title()

    def window_title(self) -> str:
        """Return the log entry window title for the active VFO label."""
        text = self.__dict__.get("_vfo_label_text", "")
        return f"Log Entry - {text}" if text else "Log Entry"

    def refresh_title(self) -> None:
        view = self.view
        if getattr(self, "vfo_label", None) is not None:
            return
        set_title = getattr(view, "setWindowTitle", None)
        if callable(set_title):
            set_title(self.window_title())

    # -- generated band/mode selector --------------------------------------

    def bind_band_mode_selector(self, selector) -> None:
        """Attach the generated selector and route its clicks to the entry."""
        self.band_mode_selector = selector
        selector.band_mode_selected.connect(self.change_to_band_and_mode)

    def change_to_band_and_mode(self, band_name: str, mode: str) -> None:
        """Tune to the last frequency used on the chosen band and mode."""
        if mode not in ["CW", "SSB", "RTTY", "FM"]:
            return
        host = self.host
        freq = fakefreq(band_name, mode)
        stored = str(
            host.get_band_memory(host._active_band_memory_key()).get(
                f"{band_name}|{mode}", ""
            )
        )
        if stored.isnumeric() and getband(stored) == band_name:
            freq = str(int(stored) / 1000)
        if not freq:
            return
        host.change_freq(freq)
        vfo = round(float(freq) * 1000)
        if mode == "CW":
            mode = host.rig_control.last_cw_mode
        if mode == "RTTY":
            mode = host.rig_control.last_data_mode
        host.change_mode(mode, intended_freq=vfo)

    def configure_band_modes(
        self, contest=None, contest_settings=None, pref=None
    ) -> tuple:
        """Compute the contest's band/mode columns and update the selector."""
        host = self.host
        if contest is None:
            contest = getattr(host, "contest", None)
        if contest_settings is None:
            contest_settings = getattr(host, "contest_settings", {}) or {}
        if pref is None:
            pref = self.pref
        radio = getattr(host, "radio_state", None)
        rig_mode = ""
        if radio is not None:
            getter = getattr(radio, "get", None)
            if callable(getter):
                rig_mode = getter("mode", "") or ""
            else:
                rig_mode = getattr(radio, "mode", "") or ""
        if not rig_mode:
            rig_mode = getattr(host, "current_mode", "") or ""
        columns = build_band_mode_columns(
            contest,
            contest_settings,
            pref,
            current_mode=rig_mode,
        )
        self.band_mode_columns = columns
        selector = self.__dict__.get("band_mode_selector")
        if selector is not None:
            selector.set_options(columns)
        self._refresh_band_indicator()
        return columns

    def _refresh_band_indicator(self) -> None:
        selector = self.__dict__.get("band_mode_selector")
        if selector is None:
            return
        band = self.__dict__.get("_band_indicator_band", "")
        mode = getattr(self.host, "current_mode", "") or ""
        if band and mode:
            selector.set_current_mode(mode)
            selector.set_active_band(band, mode)
        else:
            selector.clear_active_band()

    def set_band_indicator(self, band: str) -> None:
        """Highlight *band* in the generated selector for the current mode."""
        self._band_indicator_band = band or ""
        self._refresh_band_indicator()

    def apply_band_preferences(self) -> None:
        """Refresh the band/mode columns after preference changes."""
        if self.pref.get("bands", []) == []:
            self.pref["bands"] = list(DEFAULT_BANDS)
        self.configure_band_modes()

    # -- run/S&P, CW speed, CW entry and auto-CQ ---------------------------

    def _auto_cq_delay_from_pref(self) -> int:
        try:
            return int(self.pref.get("auto_cq_interval", 15)) * 1000
        except (TypeError, ValueError):
            return 15000

    def wire_cw(self) -> None:
        """Connect CW speed/entry widgets to the entry handlers."""
        speed = getattr(self, "cw_speed", None)
        if speed is not None:
            speed.valueChanged.connect(self.cwspeed_spinbox_changed)
        entry = getattr(self, "cw_entry", None)
        if entry is not None:
            entry.textChanged.connect(self.handle_text_change)
            entry.returnPressed.connect(self.toggle_cw_entry)
            if isinstance(self.host, QtCore.QObject):
                entry.installEventFilter(self.host)

    def hide_cw_indicators(self) -> None:
        for name in ("cw_entry", "leftdot", "cwprogressBar", "rightdot"):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.hide()

    def apply_cw_preferences(self) -> None:
        """Apply Run/S&P and auto-CQ timing preferences to this entry."""
        self.run_state = bool(self.pref.get("run_state", False))
        if self.run_state:
            self.radioButton_run.setChecked(True)
        else:
            self.radioButton_sp.setChecked(True)
        self.auto_cq_delay = self._auto_cq_delay_from_pref()

    def set_cw_speed(self, speed: int) -> None:
        """Set the CW speed spinbox (and through it the CW/radio speed)."""
        widget = getattr(self, "cw_speed", None)
        if widget is not None:
            widget.setValue(int(speed))

    def set_cw_speed_visible(self, visible: bool) -> None:
        widget = getattr(self, "cw_speed", None)
        if widget is not None:
            widget.show() if visible else widget.hide()

    def cwspeed_spinbox_changed(self) -> None:
        """Triggered when value of CW speed in the spinbox changes."""
        host = self.host
        speed = self.cw_speed.value()
        self.pref["cw_speed"] = speed
        if host.cw is None:
            return
        host.cw.speed = speed
        if host.cw.servertype == 1:
            host.cw.sendcw(f"\x1b2{host.cw.speed}")
        if host.cw.servertype in (2, 4):
            host.cw.set_winkeyer_speed(host.cw.speed)
        if host.rig_control and host._radio_cw_type() == "cat":
            host.rig_control.set_cw_speed(host.cw.speed)

    def set_running(self, run: bool) -> None:
        """Set Run/S&P. Avoid re-reading all state when nothing changed."""
        if run != self.run_state:
            if run:
                self.radioButton_run.setChecked(True)
            else:
                self.radioButton_sp.setChecked(True)
            self.run_sp_buttons_clicked()

    def toggle_run_sp(self) -> None:
        """Toggle between Run and S&P."""
        self.set_running(not self.run_state)

    def run_sp_buttons_clicked(self) -> None:
        """Handle Run/S&P mode changes."""
        self.run_state = bool(self.radioButton_run.isChecked())
        self.pref["run_state"] = self.run_state
        Preferences.save()
        macros = getattr(self.host, "macros", None)
        if macros is not None:
            macros.read()
        self.check_esm()

    def toggle_cw_entry(self) -> None:
        """Toggle the CW entry field on and off."""
        self.cw_entry_visible = not self.cw_entry_visible
        entry = self.cw_entry
        if self.cw_entry_visible:
            app = QtWidgets.QApplication.instance()
            self.last_focus = app.focusWidget() if app is not None else None
            entry.clear()
            entry.show()
            entry.setFocus()
            return
        entry.hide()
        entry.clearFocus()
        if self.last_focus:
            self.last_focus.setFocus()

    def handle_text_change(self) -> None:
        """Send changes in the CW entry field."""
        host = self.host
        newtext = self.cw_entry.text()
        if len(newtext) < len(self.oldtext):
            self.oldtext = newtext
            return
        if host._radio_cw_type() == "cat" and host.rig_control is not None:
            host.rig_control.sendcw(newtext[len(self.oldtext) :])
        elif host.cw is not None:
            host.cw.sendcw(newtext[len(self.oldtext) :])
        self.oldtext = newtext

    def start_auto_cq(self, now=None) -> None:
        """Start periodic F1 CQ with the progress indicator."""
        now = now or datetime.datetime.now(tz=datetime.UTC)
        leftdot = getattr(self, "leftdot", None)
        if leftdot is not None:
            leftdot.show()
        progress = getattr(self, "cwprogressBar", None)
        if progress is not None:
            progress.setValue(100)
            progress.show()
        self.auto_cq = True
        self.auto_cq_then = now
        self.auto_cq_time = now + datetime.timedelta(milliseconds=self.auto_cq_delay)

    def stop_auto_cq(self) -> None:
        """Stop auto-CQ and hide its progress indicator."""
        self.auto_cq = False
        leftdot = getattr(self, "leftdot", None)
        if leftdot is not None:
            leftdot.hide()
        progress = getattr(self, "cwprogressBar", None)
        if progress is not None:
            progress.hide()

    def radio_housekeeping(self, now) -> None:
        """Update auto-CQ progress and trigger the next CQ when due."""
        if self.auto_cq is not True:
            return
        total_duration = self.auto_cq_time - self.auto_cq_then
        elapsed_duration = now - self.auto_cq_then
        if total_duration.total_seconds() > 0:
            percentage_complete = int(
                (elapsed_duration.total_seconds() / total_duration.total_seconds())
                * 100
            )
            percentage_complete = min(100, percentage_complete)
            progress = getattr(self, "cwprogressBar", None)
            if progress is not None:
                progress.setValue(100 - percentage_complete)

        if now > self.auto_cq_time:
            self.auto_cq_then = now
            self.auto_cq_time = now + datetime.timedelta(
                milliseconds=self.auto_cq_delay
            )
            self.press_function_key("F1")

    def press_function_key(self, key_name: str, rttysendrx: bool = True) -> None:
        """Run a named function key (F1-F12) in this entry's context."""
        self.process_function_key(self.fkey_widgets.get(key_name), rttysendrx)

    # -- macro buttons, command buttons and macro expansion ----------------

    def make_button_blue(self, the_button) -> None:
        """Turn *the_button* blue in the ESM/macro button style."""
        if the_button is not None:
            the_button.setStyleSheet(
                f"background-color: {catppuccin.BLUE}; color: {catppuccin.BASE};"
            )

    def make_button_green(self, the_button) -> None:
        """Turn *the_button* green in the ESM/macro button style."""
        if the_button is not None:
            the_button.setStyleSheet(
                f"background-color: {catppuccin.GREEN}; color: {catppuccin.BASE};"
            )

    def restore_button_color(self, the_button) -> None:
        """Restore *the_button* to its normal style."""
        the_button.setStyleSheet("")

    def bind_macro_buttons(self) -> None:
        """Collect F1-F12 and bind each button to this entry's handler."""
        self.fkey_widgets = {
            f"F{index}": getattr(self, f"F{index}", None) for index in range(1, 13)
        }
        for button in self.fkey_widgets.values():
            if button is None:
                continue
            button.clicked.connect(
                lambda _checked=False, widget=button: self.process_function_key(widget)
            )
            button.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.CustomContextMenu)
            button.customContextMenuRequested.connect(
                lambda _pos, widget=button, entry=self: self.host.macros.edit(
                    entry, widget
                )
            )

    def bind_command_buttons(self) -> None:
        """Bind the entry's command buttons to entry/host actions."""
        import not1mm.actions

        host = self.host
        log_it = getattr(self, "log_it", None)
        if log_it is not None:
            log_it.clicked.connect(self.save_contact)
        wipe = getattr(self, "wipe", None)
        if wipe is not None:
            wipe.clicked.connect(
                lambda _checked=False: not1mm.actions.CLEAR_INPUTS(host, self)
            )
        esc_stop = getattr(self, "esc_stop", None)
        if esc_stop is not None:
            esc_stop.clicked.connect(lambda _checked=False: self._call_host("stop_all"))
        mark = getattr(self, "mark", None)
        if mark is not None:
            mark.clicked.connect(
                lambda _checked=False: self._call_host(
                    "mark_spot",
                    comment=getattr(host, "current_mode", ""),
                    marked=True,
                )
            )
        spot_it = getattr(self, "spot_it", None)
        if spot_it is not None:
            spot_it.clicked.connect(lambda _checked=False: self._call_host("spot_dx"))

    def _call_host(self, name: str, *args, **kwargs):
        method = getattr(self.host, name, None)
        if callable(method):
            return method(*args, **kwargs)
        return None

    def show_CW_macros(self) -> None:
        """Show/hide the macro button rows."""
        host = self.host
        if host is not None and hasattr(host, "_radio_sound_output"):
            voice_available = has_output_device(host._radio_sound_output())
            host.voice_output_available = voice_available
            is_phone_mode = host._is_phone_mode()
        else:
            voice_available = True
            is_phone_mode = False
        hide_for_missing_audio = is_phone_mode and not voice_available

        fkeys = self.__dict__.get("fkey_widgets")
        if fkeys is None:
            fkeys = getattr(host, "fkey_widgets", {}) or {}
        for function_key in fkeys.values():
            if function_key is not None:
                function_key.setEnabled(not hide_for_missing_audio)

        show = bool(self.pref.get("cw_macros")) and not hide_for_missing_audio
        for name in ("Button_Row1", "Button_Row2"):
            widget = getattr(self, name, None)
            if widget is not None:
                widget.show() if show else widget.hide()

    def show_command_buttons(self) -> None:
        """Show/hide the command button row."""
        widget = getattr(self, "Command_Buttons", None)
        if widget is None:
            return
        if self.pref.get("command_buttons", False) is True:
            widget.show()
        else:
            widget.hide()

    def process_macro(self, macro: str, cut: bool = True) -> str:
        """Process macro substitutions for this entry."""
        host = self.host
        if self.current_sn is not None:
            next_serial = str(self.current_sn)
        else:
            next_serial = ""

        result = host.database.get_last_serial()
        prev_serial = str(result.get("serial_nr", "1")).zfill(3)
        macro = macro.upper()
        macro = macro.replace(  # handle EXCH first so it can contain more macros
            "{EXCH}", host.contest_settings.get("SentExchange", "xxx")
        )
        if macro.split(" ", 1)[0] == "001":
            macro = macro.replace("001", "#", 1)
        macro = macro.replace("#", host.format_serial(next_serial, cut))
        macro = macro.replace("{MYCALL}", host.station.get("Call", ""))
        macro = macro.replace("{MYGRID}", host.station.get("GridSquare", ""))
        macro = macro.replace("{HISCALL}", self.callsign.text())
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
        extras = self.extra_edits()
        other1 = extras[0].text() if extras else ""
        other2 = extras[1].text() if len(extras) > 1 else ""
        macro = macro.replace("{OTHER1}", other1)
        macro = macro.replace("{OTHER2}", other2)
        snt = self.fields.edit("SNTText")
        macro = macro.replace(
            "{SNT}", host.format_rst(snt.text() if snt is not None else "", cut)
        )
        sent_nr = self.fields.by_column("SentNr")
        sent_nr_text = sent_nr.edit.text() if sent_nr is not None else other1
        macro = macro.replace("{SENTNR}", host.format_serial(sent_nr_text, cut))
        macro = macro.replace("{PREVNR}", host.format_serial(str(prev_serial), cut))
        macro = macro.replace("{PREVCALL}", self.previous_contact.get("Call", ""))

        if "{TX}" in macro:
            macro = macro.replace("{TX}", "")
            host.ptt_on()
        if "{RX}" in macro:
            macro = macro.replace("{RX}", "")
            host.ptt_off()
        if "{TX/RX}" in macro:
            macro = macro.replace("{TX/RX}", "")
            if host.rig_control:
                ptt_state = host.rig_control.get_ptt()
                logger.debug(f"PTT State: {ptt_state} (type={type(ptt_state)})")
                if str(ptt_state) == "0":
                    host.ptt_on()
                else:
                    host.ptt_off()
        if "{LOGIT}" in macro:
            macro = macro.replace("{LOGIT}", "")
            self.save_contact()
        if "{MARK}" in macro:
            macro = macro.replace("{MARK}", "")
            host.mark_spot(comment=host.current_mode, marked=True)
        if "{SPOT}" in macro:
            macro = macro.replace("{SPOT}", "")
            host.spot_dx()
        if "{RUN}" in macro:
            macro = macro.replace("{RUN}", "")
            self.set_running(True)
        if "{SANDP}" in macro:
            macro = macro.replace("{SANDP}", "")
            self.set_running(False)
        if "{WIPE}" in macro:
            macro = macro.replace("{WIPE}", "")
            self.clearinputs()
        for memory in range(11):
            token = f"{{VOICE{memory}}}"
            if token in macro:
                macro = macro.replace(token, "")
                if host.rig_control:
                    host.rig_control.sendvoicememory(memoryspot=memory)
        return macro

    def process_function_key(self, function_key=None, rttysendrx: bool = True) -> None:
        """Run a function-key macro in this entry's context."""
        host = self.host
        if function_key is None:
            function_key = getattr(host, "F1", None)
        if function_key is None:
            return
        logger.debug("Function Key: %s", function_key.text())
        if function_key is self.fkey_widgets.get("F1") and self.run_state:
            host.mark_cq()
        if host._is_phone_mode():
            host.voice_output_available = has_output_device(host._radio_sound_output())
            if not host.voice_output_available:
                self.show_CW_macros()
                logger.warning("No available output sound device for voice keying.")
                return
        if function_key.toolTip()[0:3] == "RI:":
            if host.rig_control:
                host.rig_control.send_cat_string(function_key.toolTip()[3:])
            return
        if host.n1mm:
            host.n1mm.radio_info["FunctionKeyCaption"] = function_key.text()
        if host._is_phone_mode():
            host.voice_process.voice_string(self.process_macro(function_key.toolTip()))
            return
        if host.radio_state.get("mode") in [
            "RTTY",
            "USB-D",
            "LSB-D",
            "PKTLSB",
            "PKTUSB",
            "DIGI-U",
            "DIGI-L",
        ]:
            host.fldigi_util.send_string(
                self.process_macro(function_key.toolTip()), rxafter=rttysendrx
            )
            return
        if host.cw:
            macro_contests = self.process_macro(function_key.toolTip())
            if macro_contests == "":
                return
            if host._radio_cw_type() == "cat" and host.rig_control is not None:
                host.rig_control.sendcw(macro_contests + " ")
                return
            host.cw.sendcw(macro_contests + " ")
            if host._radio_cw_type() == "winkeyer":
                time.sleep(0.2)


class LogEntryWindow(QtWidgets.QDockWidget):
    """Dockable log entry window backed by a LogEntry controller."""

    BASE_TITLE = "Log Entry"

    def __init__(self, host=None, pref=None, parent=None):
        super().__init__(parent)
        load_ui(self, fsutils.APP_DATA_PATH / "logentry.ui")
        self.setObjectName("log-entry-window")
        self.setWindowTitle(self.BASE_TITLE)
        self.log_entry = LogEntry(host, pref)
        self.log_entry.bind_view(self)
        self.log_entry.build_fields()
        self.band_mode_selector = BandModeSelector(self.bandModePanel)
        panel_layout = QtWidgets.QVBoxLayout(self.bandModePanel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.addWidget(self.band_mode_selector)
        self.log_entry.bind_band_mode_selector(self.band_mode_selector)
        self.log_entry.configure_band_modes()
        self.log_entry.bind_macro_buttons()
        self.log_entry.bind_command_buttons()
        self.log_entry.wire_callsign()
        self.log_entry.wire_fields()
        self.log_entry.wire_cw()
        self.radioButton_run.clicked.connect(self.log_entry.run_sp_buttons_clicked)
        self.radioButton_sp.clicked.connect(self.log_entry.run_sp_buttons_clicked)
        self.log_entry.hide_cw_indicators()
        self.log_entry.apply_cw_preferences()

    def apply_preferences(self) -> None:
        """Apply entry-related UI preferences to this window."""
        entry = self.log_entry
        entry.apply_cw_preferences()
        entry.apply_band_preferences()
        entry.show_command_buttons()
        entry.show_CW_macros()
        entry.set_call_history_visible(bool(entry.pref.get("use_call_history", False)))
        entry.update_esm_dict()

    def retranslate(self) -> None:
        """Re-apply the current interface language to this window."""
        retranslate_widget(self)
        self.setWindowTitle(self.log_entry.window_title())
