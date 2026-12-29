"""SSA Manadstest SSB plugin

Find rules at: https://hfcontest.ssa.se/ssa-mt/regler.html
"""

# SSA Manadstest - Swedish monthly HF contest, SSB mode.
#   Exchange:   RST + serial number + 6-character Maidenhead locator
#   Example:    59 01 JP75XX
#   Multipliers: unique 4-character locator prefixes per band
#   Score:      total QSO points * total multipliers
#   QSO points: 2 per valid QSO

from not1mm.lib.contest import ContestBase, output_cabrillo_line
from not1mm.lib.modes import DIGITAL_MODES, normalize_mode
from not1mm.lib.version import __version__

VALID_LOCATORS = {
    "JO57",
    "JO58",
    "JO59",
    "JO65",
    "JO66",
    "JO67",
    "JO68",
    "JO69",
    "JO75",
    "JO76",
    "JO77",
    "JO78",
    "JO79",
    "JO86",
    "JO87",
    "JO88",
    "JO89",
    "JO96",
    "JO97",
    "JO98",
    "JO99",
    "JP53",
    "JP60",
    "JP61",
    "JP62",
    "JP63",
    "JP64",
    "JP70",
    "JP71",
    "JP72",
    "JP73",
    "JP74",
    "JP75",
    "JP76",
    "JP80",
    "JP81",
    "JP82",
    "JP83",
    "JP84",
    "JP85",
    "JP86",
    "JP87",
    "JP88",
    "JP90",
    "JP92",
    "JP93",
    "JP94",
    "JP95",
    "JP96",
    "JP97",
    "JP98",
    "KP03",
    "KP04",
    "KP05",
    "KP06",
    "KP07",
    "KP08",
    "KP09",
    "KP15",
    "KP16",
    "KP17",
    "KP18",
    "KP25",
    "KP26",
}


def _validate_field(widget, valid):
    """Color widget red if invalid, reset otherwise"""
    if valid:
        widget.setStyleSheet("")
    else:
        widget.setStyleSheet("background-color: #5c0000;")


def _check_rst(value, rst_min=11, rst_max=59):
    """Return True if value is a valid RST in range"""
    try:
        v = int(value)
        return rst_min <= v <= rst_max
    except ValueError:
        return False


def _check_nr(value):
    """Return True if value is a valid serial number"""
    try:
        v = int(value)
        return 1 <= v <= 999
    except ValueError:
        return False


def _check_locator(value):
    """Return True if value is a valid 6-char Swedish contest locator"""
    if len(value) != 6:
        return False
    prefix = value[:4].upper()
    suffix = value[4:].upper()
    return prefix in VALID_LOCATORS and suffix.isalpha()


class Contest(ContestBase):
    """SSA Manadstest, SSB."""

    DisplayName = "SSA MT SSB"
    CabrilloName = "SSA-MT-SSB"
    Mode = "SSB"
    EXCHANGE_HINT = "# LocXXXX"
    DupeType = 2  # once per band
    PointsPerContact = 2
    LogInfo = [
        "YYYY-MM-DD HH:MM:SS",
        "Call",
        "Freq",
        "Snt",
        "Rcv",
        "SentNr",
        "RcvNr",
        "Exchange1",
        "PTS",
    ]
    EntryWindowInfo = (
        "SNTText",
        450,
        "RCVText",
        450,
        "RcvNrText",
        625,
        "Exchange1Text",
        615,
    )
    FrameText = ("Sent", "Received", "Nr", "Locator")
    AccessibleNames = (
        "Signal report Sent",
        "RST Received",
        "Received Serial Number",
        "Received Locator",
    )
    # Each contacted locator square -- the first four characters of the
    # exchange -- once per band.
    NumMults = 1
    Multiplier1Name = "Exchange"
    MultSqlString = "Exchange"
    IsMult1Per = 1

    # Whether the running exchange has already been sent in this contact; the
    # search-and-pounce half of the ESM machine needs it.
    _exch_sent = False

    def init_contest(self, entry):
        """Setup plugin"""
        self._exch_sent = False
        super().init_contest(entry)

    def interface(self, entry):
        """Setup user interface"""
        super().interface(entry)
        entry.fields.SNTText.setReadOnly(False)

    def set_contact_vars(self, contact, entry):
        """Map UI fields to contact record"""
        parent = self.parent
        contact["SNT"] = entry.fields.SNTText.text()
        contact["RCV"] = entry.fields.RCVText.text() or "59"
        contact["SentNr"] = entry.current_sn
        contact["GridSquare"] = parent.contest_settings.get("SentExchange", "")
        contact["NR"] = entry.fields.RcvNrText.text()
        contact["Exchange1"] = entry.fields.Exchange1Text.text()

    def prefill_contact(self, call, band=None, mode=None, fields=None, entry=None):
        """Offer the received locator and the sent report."""
        previous = fields.get("_previous") or {}
        history = fields.get("_history") or {}
        locator = previous.get("Exchange1") or history.get("Loc1") or ""
        return {"SNT": "59", "Exchange1": str(locator)}

    def mult_sql(self, slot):
        """The locator square is the first four characters of the exchange."""
        if slot == 1:
            return (
                "CASE WHEN typeof(Exchange1) = 'text' "
                "AND LENGTH(Exchange1) >= 4 "
                "THEN SUBSTR(Exchange1, 1, 4) END"
            )
        return super().mult_sql(slot)

    def mult_value(self, slot, contact):
        """The same key in Python, for the log and the replay."""
        if slot != 1:
            return super().mult_value(slot, contact)
        exchange = str(contact.get("Exchange1", "") or "")
        return exchange[:4].upper() if len(exchange) >= 4 else None

    def get_mults(self):
        """Return mult dict for RTC XML"""
        return {"locator": self.show_mults()}

    def cabrillo_mode(self, mode):
        """The sponsor's mode codes: every digital mode is DG."""
        if normalize_mode(mode) in DIGITAL_MODES:
            return "DG"
        return super().cabrillo_mode(mode)

    def cabrillo_qso_line(self, contact):
        """The SSA line: report, a three-digit serial and two locators."""
        the_date_and_time = contact.get("TS", "")
        loggeddate = the_date_and_time[:10]
        loggedtime = the_date_and_time[11:13] + the_date_and_time[14:16]
        frequency = str(round(contact.get("Freq", 0))).rjust(5)
        return (
            f"QSO: {frequency} {self.cabrillo_mode(contact.get('Mode', ''))} "
            f"{loggeddate} {loggedtime} "
            f"{contact.get('StationPrefix', '').ljust(13)} "
            f"{str(contact.get('SNT', '')).ljust(3)} "
            f"{str(contact.get('SentNr', '0')).zfill(3)} "
            f"{contact.get('GridSquare', '').ljust(6)} "
            f"{contact.get('Call', '').ljust(13)} "
            f"{str(contact.get('RCV', '')).ljust(3)} "
            f"{str(contact.get('NR', '0')).zfill(3)} "
            f"{contact.get('Exchange1', '')}"
        )

    def _cabrillo_header(self, file_descriptor, file_encoding):
        """The SSA header: no LOCATION, and one ADDRESS line per address line."""
        parent = self.parent
        station = parent.station
        settings = parent.contest_settings

        def line(text):
            output_cabrillo_line(text, "\r\n", file_descriptor, file_encoding)

        line("START-OF-LOG: 3.0")
        line(f"CREATED-BY: Not1MM v{__version__}")
        line(f"CONTEST: {self.CabrilloName}")
        if station.get("Club", ""):
            line(f"CLUB: {station.get('Club', '').upper()}")
        line(f"CALLSIGN: {station.get('Call', '')}")
        line(f"CATEGORY-OPERATOR: {settings.get('OperatorCategory', '')}")
        line(f"CATEGORY-ASSISTED: {settings.get('AssistedCategory', '')}")
        line(f"CATEGORY-BAND: {settings.get('BandCategory', '')}")
        line(f"CATEGORY-MODE: {settings.get('ModeCategory', '')}")
        if settings.get("OverlayCategory", "") != "N/A":
            line(f"CATEGORY-OVERLAY: {settings.get('OverlayCategory', '')}")
        line(f"GRID-LOCATOR: {station.get('GridSquare', '')}")
        line(f"CATEGORY-POWER: {settings.get('PowerCategory', '')}")
        line(f"CLAIMED-SCORE: {self.calc_score()}")
        ops = ""
        for op in parent.database.get_ops():
            ops += f"{op.get('Operator', '')}, "
        if station.get("Call", "") not in ops:
            ops += f"@{station.get('Call', '')}"
        else:
            ops = ops.rstrip(", ")
        line(f"OPERATORS: {ops}")
        line(f"NAME: {station.get('Name', '')}")
        line(f"ADDRESS: {station.get('Street1', '')}")
        line(f"ADDRESS: {station.get('City', '')}")
        line(f"ADDRESS: {station.get('Zip', '')}")
        line(f"ADDRESS: {station.get('Country', '')}")
        line(f"ADDRESS: {station.get('Email', '')}")

    def process_esm(self, entry, new_focused_widget=None, with_enter=False):
        """ESM State Machine"""
        parent = self.parent
        if new_focused_widget is not None:
            entry.current_widget_object = new_focused_widget
        focused = getattr(entry, "current_widget_object", None)

        if focused is entry.callsign:
            self._exch_sent = False

        _validate_field(
            entry.fields.SNTText,
            not entry.fields.SNTText.text() or _check_rst(entry.fields.SNTText.text()),
        )
        _validate_field(
            entry.fields.RCVText,
            not entry.fields.RCVText.text() or _check_rst(entry.fields.RCVText.text()),
        )
        _validate_field(
            entry.fields.RcvNrText,
            not entry.fields.RcvNrText.text()
            or _check_nr(entry.fields.RcvNrText.text()),
        )
        _validate_field(
            entry.fields.Exchange1Text,
            not entry.fields.Exchange1Text.text()
            or _check_locator(entry.fields.Exchange1Text.text()),
        )

        for a_button in entry.fkey_widgets.values():
            entry.restore_button_color(a_button)

        buttons_to_send = []

        if parent.pref.get("run_state"):
            if focused is entry.callsign:
                if len(entry.callsign.text()) < 3:
                    entry.make_button_green(entry.esm_dict["CQ"])
                    buttons_to_send.append(entry.esm_dict["CQ"])
                    entry.esm_call_sent = ""
                elif entry.is_dupe:
                    entry.make_button_green(entry.esm_dict["QSOB4"])
                    buttons_to_send.append(entry.esm_dict["QSOB4"])
                elif len(entry.callsign.text()) > 2:
                    entry.make_button_green(entry.esm_dict["HISCALL"])
                    entry.make_button_green(entry.esm_dict["EXCH"])
                    buttons_to_send.append(entry.esm_dict["HISCALL"])
                    buttons_to_send.append(entry.esm_dict["EXCH"])

            elif focused is entry.fields.RcvNrText:
                if entry.fields.RcvNrText.text() == "":
                    entry.make_button_green(entry.F11)
                    buttons_to_send.append(entry.F11)
                else:
                    if with_enter is True:
                        entry.fields.Exchange1Text.setFocus()
                        return

            elif focused is entry.fields.Exchange1Text:
                if entry.fields.Exchange1Text.text() == "":
                    entry.make_button_green(entry.F12)
                    buttons_to_send.append(entry.F12)
                else:
                    # If the operator corrected a busted callsign after the
                    # exchange was already sent, resend the corrected call
                    # ahead of the QRZ/TU macro so the other station logs the
                    # right callsign before the QSO is wiped.
                    if (
                        parent.pref.get("esm_send_corrected_call")
                        and entry.esm_call_sent
                        and entry.callsign.text() != entry.esm_call_sent
                    ):
                        entry.make_button_green(entry.esm_dict["HISCALL"])
                        buttons_to_send.append(entry.esm_dict["HISCALL"])
                    entry.make_button_green(entry.esm_dict["QRZ"])
                    buttons_to_send.append(entry.esm_dict["QRZ"])
                    buttons_to_send.append("LOGIT")

            if with_enter is True and bool(len(buttons_to_send)):
                for button in buttons_to_send:
                    if button:
                        if button == "LOGIT":
                            if (
                                not _check_rst(entry.fields.SNTText.text())
                                or not _check_rst(entry.fields.RCVText.text())
                                or not _check_nr(entry.fields.RcvNrText.text())
                                or not _check_locator(entry.fields.Exchange1Text.text())
                            ):
                                return
                            entry.save_contact()
                            entry.esm_call_sent = ""
                            continue
                        if button == entry.esm_dict.get("HISCALL"):
                            entry.esm_call_sent = entry.callsign.text()
                        entry.process_function_key(button)
                if entry.is_dupe:
                    return
                if focused is entry.callsign and len(entry.callsign.text()) > 2:
                    entry.fields.RcvNrText.setFocus()
        else:
            if focused is entry.callsign:
                if entry.is_dupe:
                    entry.make_button_green(entry.esm_dict["QSOB4"])
                    buttons_to_send.append(entry.esm_dict["QSOB4"])
                elif len(entry.callsign.text()) > 2:
                    entry.make_button_green(entry.esm_dict["MYCALL"])
                    buttons_to_send.append(entry.esm_dict["MYCALL"])

            elif focused is entry.fields.RcvNrText:
                if entry.fields.RcvNrText.text() == "":
                    entry.make_button_green(entry.F11)
                    buttons_to_send.append(entry.F11)
                else:
                    if with_enter is True:
                        entry.fields.Exchange1Text.setFocus()
                        return

            elif focused is entry.fields.Exchange1Text:
                if entry.fields.Exchange1Text.text() == "":
                    entry.make_button_green(entry.F12)
                    buttons_to_send.append(entry.F12)
                elif not self._exch_sent:
                    entry.make_button_green(entry.esm_dict["EXCH"])
                    buttons_to_send.append(entry.esm_dict["EXCH"])
                    if with_enter is True:
                        self._exch_sent = True
                else:
                    entry.make_button_green(entry.esm_dict["EXCH"])
                    buttons_to_send.append("LOGIT")

            if with_enter is True and bool(len(buttons_to_send)):
                for button in buttons_to_send:
                    if button:
                        if button == "LOGIT":
                            if (
                                not _check_rst(entry.fields.SNTText.text())
                                or not _check_rst(entry.fields.RCVText.text())
                                or not _check_nr(entry.fields.RcvNrText.text())
                                or not _check_locator(entry.fields.Exchange1Text.text())
                            ):
                                return
                            entry.save_contact()
                            continue
                        entry.process_function_key(button)
                if focused is entry.callsign:
                    entry.fields.RcvNrText.setFocus()

    def populate_history_info_line(self, entry):
        """Fill history info label from call history"""
        parent = self.parent
        result = parent.database.fetch_call_history(entry.callsign.text())
        if result:
            name = result.get("Name", "") or ""
            loc = result.get("Loc1", "") or ""
            usertext = result.get("UserText", "") or ""
            info = ", ".join(
                x for x in [result.get("Call", ""), name, loc, usertext] if x
            )
            entry.history_info.setText(info)
        else:
            entry.history_info.setText("")

    def check_call_history(self, entry):
        """Pre-fill locator from call history if available"""
        parent = self.parent
        result = parent.database.fetch_call_history(entry.callsign.text())
        if result:
            entry.history_info.setText(f"{result.get('UserText', '')}")
            if entry.fields.Exchange1Text.text() == "":
                entry.fields.Exchange1Text.setText(f"{result.get('Loc1', '')}")
