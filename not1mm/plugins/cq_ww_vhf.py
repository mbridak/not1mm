"""CQ World-Wide VHF Contest

Find rules at: https://cqww-vhf.com/rules/

50 MHz and 144 MHz, once per band.  The exchange is the four-character grid
locator; the multiplier is each grid worked once per band, and a rover counts
the grids again from each new location -- which is why the sent grid is part of
the key.  The digital weekend is a separate Cabrillo contest name.
"""

import logging

from not1mm.lib.contest import ContestBase
from not1mm.lib.ham_utility import get_logged_band
from not1mm.lib.modes import DIGITAL_MODES, normalize_mode

logger = logging.getLogger(__name__)


def normalize_grid(text: str) -> str:
    """Extract a valid 4-character Maidenhead grid locator from text.

    A valid locator is two letters, two digits, e.g. EM15.
    Longer locators are truncated to their 4-character field designator.
    """

    candidate = text.upper().strip().split()[0] if text.strip() else ""
    if len(candidate) >= 4:
        candidate = candidate[:4]
    if len(candidate) == 4 and candidate[:2].isalpha() and candidate[2:].isdigit():
        return candidate
    return ""


def validate_exchange(text: str) -> bool:
    """Return True if the text contains a valid 4-character grid."""

    return normalize_grid(text) != ""


def contest_name_for(contest_settings: dict) -> str:
    """Return the correct Cabrillo contest name based on the mode category.

    The digital weekend uses CQ-VHF-DIGI, everything else CQ-VHF-SSBCW.
    """

    mode_category = contest_settings.get("ModeCategory", "")
    return "CQ-VHF-DIGI" if mode_category == "DIGITAL" else "CQ-VHF-SSBCW"


def category_mode(mode_category: str) -> str:
    """Map not1mm mode category to a valid Cabrillo CATEGORY-MODE value.

    Valid entries for the CQ WW VHF robot are: SSB CW DG FM MIXED.
    """

    mapping = {
        "MIXED": "MIXED",
        "CW": "CW",
        "PHONE": "SSB",
        "RTTY": "DG",
        "DIGITAL": "DG",
        "SSB": "SSB",
        "FM": "FM",
        "SSB+CW": "MIXED",
        "SSB+CW+DIGITAL": "MIXED",
        "PSK": "DG",
    }
    return mapping.get(mode_category.upper(), mode_category)


class Contest(ContestBase):
    """CQ World-Wide VHF Contest."""

    DisplayName = "CQ WW VHF"
    CabrilloName = "CQ-VHF-SSBCW"
    Mode = "BOTH"  # CW SSB BOTH RTTY
    Bands = (50, 144)
    PointsRules = "6m, 1, 2m, 2"
    EXCHANGE_HINT = "4-character grid square"
    SOAPBOX_HINT = "CQ WW VHF - Exchange is your 4 digit gridsquare"
    DupeType = 5  # the contest decides: once per call, band and sent grid
    SupportsFT8 = True
    LocationFallback = "DX"
    # Only the sent and received grids are used; the RSTs are hidden.
    EntryWindowInfo = ("SntNrText", 625, "RcvNrText", 625)
    FrameText = ("Sent Grid", "Grid")
    AccessibleNames = (
        "Sent Grid",
        "Gridsquare",
    )
    LogInfo = [
        "YYYY-MM-DD HH:MM:SS",
        "Call",
        "Freq",
        "Mode",
        "SentNr",
        "RcvNr",
        "PTS",
    ]
    # A grid once per band, and again from each new rover location, so the sent
    # grid joins the received grid in the key.
    NumMults = 1
    Multiplier1Name = "Grid"
    MultSqlString = "NR"
    IsMult1Per = 1

    def mult_sql(self, slot):
        """The grid pair as SQL, for counting the log.

        Only a text ``NR`` is a grid; a numeric one is not a multiplier.
        """
        if slot == 1:
            return "CASE WHEN typeof(NR) = 'text' THEN NR || ':' || SentNr END"
        return super().mult_sql(slot)

    def mult_value(self, slot, contact):
        """The received grid and the sent grid, for the key."""
        if slot == 1:
            grid = contact.get("NR", "")
            if not isinstance(grid, str) or not grid:
                return None
            return f"{grid}:{contact.get('SentNr', '')}"
        return super().mult_value(slot, contact)

    def get_mults(self):
        """The score page wants the grid-square id."""
        return {"gridsquare": self.show_mults()}

    def recalculate_mults(self):
        """No marks: the multipliers are counted from the log (see show_mults)."""

    def set_contact_vars(self, contact, entry):
        """The grids; neither RST is used."""
        contact["SNT"] = ""
        contact["RCV"] = ""
        contact["NR"] = normalize_grid(entry.fields.RcvNrText.text())
        contact["SentNr"] = normalize_grid(entry.fields.SntNrText.text())

    def validate(self, entry):
        """Validate the exchange entry."""
        return validate_exchange(entry.fields.RcvNrText.text())

    def specific_contest_check_dupe(self, call, contact=None, entry=None):
        """A dupe is the same call on the same band from the same grid.

        A rover counts the grids again from each new location, so the sent
        grid is part of the dupe rule too.
        """
        parent = self.parent
        contact = contact or (entry.contact if entry is not None else {})
        band = contact.get("Band", "")
        sentnr = parent.RoverLocation or parent.contest_settings.get("SentExchange", "")
        result = parent.database.exec_sql(
            "select count(*) as dupe from dxlog where ContestNR = ? "
            "and Call = ? and Band = ? and SentNr = ?;",
            (parent.database.current_contest, call, band, str(sentnr).upper()),
        )
        return {"isdupe": bool(result and result.get("dupe", 0) > 0)}

    def prefill_contact(self, call, band=None, mode=None, fields=None, entry=None):
        """Offer the sent grid (the rover location, or the set exchange)."""
        if self.parent.RoverLocation:
            sent = str(self.parent.RoverLocation)
        else:
            sent = str(self.parent.contest_settings.get("SentExchange", "")).upper()
        return {"SentNr": sent}

    def cabrillo_contest_name(self):
        """The digital weekend has its own Cabrillo contest name."""
        return contest_name_for(self.parent.contest_settings)

    def cabrillo_category_mode(self):
        """The CQ WW VHF robot's CATEGORY-MODE spelling."""
        return category_mode(self.parent.contest_settings.get("ModeCategory", ""))

    def cabrillo_mode(self, mode: str) -> str:
        """The VHF QSO mode codes: CW, PH, FM and DG."""
        mode = normalize_mode(mode)
        if mode == "FM":
            return "FM"
        if mode in DIGITAL_MODES:
            return "DG"
        return super().cabrillo_mode(mode)

    def cabrillo_qso_line(self, contact):
        """The VHF line: frequency to the MHz, and no RST."""
        the_date_and_time = contact.get("TS", "")
        loggeddate = the_date_and_time[:10]
        loggedtime = the_date_and_time[11:13] + the_date_and_time[14:16]
        frequency = str(round(contact.get("Freq", 0) / 1000)).rjust(4)
        return (
            f"QSO: {frequency} {self.cabrillo_mode(contact.get('Mode', ''))} "
            f"{loggeddate} {loggedtime} "
            f"{contact.get('StationPrefix', '').ljust(13)} "
            f"{str(contact.get('SentNr', '')).ljust(6)} "
            f"{contact.get('Call', '').ljust(13)} "
            f"{str(contact.get('NR', '')).ljust(6)}"
        )

    def ft8_handler(self, entry, the_packet: dict):
        """Log an FT8 packet as a contact, as the module's handler did."""
        entry.callsign.setText(the_packet.get("CALL"))
        entry.contact["Call"] = the_packet.get("CALL", "")
        my_grid = the_packet.get("MY_GRIDSQUARE", "")
        if my_grid:
            my_grid = normalize_grid(my_grid)
        their_grid = the_packet.get("GRIDSQUARE", "")
        if their_grid:
            their_grid = normalize_grid(their_grid)
        entry.contact["NR"] = their_grid
        entry.contact["SentNr"] = my_grid
        if the_packet.get("SUBMODE"):
            entry.contact["Mode"] = the_packet.get("SUBMODE", "ERR")
        else:
            entry.contact["Mode"] = the_packet.get("MODE", "ERR")
        entry.contact["Freq"] = round(float(the_packet.get("FREQ", "0.0")) * 1000, 2)
        entry.contact["QSXFreq"] = round(float(the_packet.get("FREQ", "0.0")) * 1000, 2)
        entry.contact["Band"] = get_logged_band(
            str(int(float(the_packet.get("FREQ", "0.0")) * 1000000))
        )
        entry.contact["SNT"] = ""
        entry.contact["RCV"] = ""
        entry.fields.SntNrText.setText(my_grid)
        entry.fields.RcvNrText.setText(their_grid)
        entry.save_contact()

    def process_esm(self, entry, new_focused_widget=None, with_enter=False):
        """ESM state machine: the grid is the exchange."""
        parent = self.parent
        if new_focused_widget is not None:
            entry.current_widget_object = new_focused_widget
        focused = getattr(entry, "current_widget_object", None)

        for a_button in (
            entry.esm_dict["CQ"],
            entry.esm_dict["EXCH"],
            entry.esm_dict["QRZ"],
            entry.esm_dict["AGN"],
            entry.esm_dict["HISCALL"],
            entry.esm_dict["MYCALL"],
            entry.esm_dict["QSOB4"],
        ):
            if a_button is not None:
                entry.restore_button_color(a_button)

        buttons_to_send = []

        if parent.pref.get("run_state"):
            if focused is entry.callsign:
                if len(entry.callsign.text()) < 3:
                    entry.make_button_green(entry.esm_dict["CQ"])
                    buttons_to_send.append(entry.esm_dict["CQ"])
                    entry.esm_call_sent = ""
                elif len(entry.callsign.text()) > 2:
                    entry.make_button_green(entry.esm_dict["HISCALL"])
                    entry.make_button_green(entry.esm_dict["EXCH"])
                    buttons_to_send.append(entry.esm_dict["HISCALL"])
                    buttons_to_send.append(entry.esm_dict["EXCH"])

            elif focused is entry.fields.RcvNrText:
                if not validate_exchange(entry.fields.RcvNrText.text()):
                    entry.make_button_green(entry.esm_dict["AGN"])
                    buttons_to_send.append(entry.esm_dict["AGN"])
                else:
                    # A corrected call has to go out again before the QSO is
                    # wiped, or the other station logs the wrong callsign.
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
                            entry.save_contact()
                            entry.esm_call_sent = ""
                            continue
                        if button == entry.esm_dict.get("HISCALL"):
                            entry.esm_call_sent = entry.callsign.text()
                        entry.process_function_key(button)
        else:
            if focused is entry.callsign:
                if len(entry.callsign.text()) > 2:
                    entry.make_button_green(entry.esm_dict["MYCALL"])
                    buttons_to_send.append(entry.esm_dict["MYCALL"])

            elif focused is entry.fields.RcvNrText:
                if not validate_exchange(entry.fields.RcvNrText.text()):
                    entry.make_button_green(entry.esm_dict["AGN"])
                    buttons_to_send.append(entry.esm_dict["AGN"])
                else:
                    entry.make_button_green(entry.esm_dict["EXCH"])
                    buttons_to_send.append(entry.esm_dict["EXCH"])
                    buttons_to_send.append("LOGIT")

            if with_enter is True and bool(len(buttons_to_send)):
                for button in buttons_to_send:
                    if button:
                        if button == "LOGIT":
                            entry.save_contact()
                            continue
                        entry.process_function_key(button)

    def populate_history_info_line(self, entry):
        """Show the call history entry for the callsign being typed."""
        parent = self.parent
        result = parent.database.fetch_call_history(entry.callsign.text())
        if result:
            entry.history_info.setText(
                f"{result.get('Call', '')}, {result.get('Name', '')}, "
                f"{result.get('Loc1', '')}, {result.get('UserText', '...')}"
            )
        else:
            entry.history_info.setText("")

    def check_call_history(self, entry):
        """Check call history DB for available data."""
        parent = self.parent
        result = parent.database.fetch_call_history(entry.callsign.text())
        if result:
            entry.history_info.setText(f"{result.get('UserText', '')}")
            if entry.fields.RcvNrText.text() == "":
                entry.fields.RcvNrText.setText(f"{result.get('Loc1', '')}")
