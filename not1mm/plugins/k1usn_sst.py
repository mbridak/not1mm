"""K1USN Slow Speed Test

Find rules at: http://www.k1usn.com/sst.html

160-10m, once per band.  The exchange is the operator's name and their
state/province/country; each one of those is a multiplier once per band, and a
station outside W/VE is not a country multiplier of its own.
"""

import logging

from not1mm.lib.contest import ContestBase
from not1mm.lib.ham_utility import get_logged_band

logger = logging.getLogger(__name__)


class Contest(ContestBase):
    """K1USN Slow Speed Test."""

    DisplayName = "K1USN SLOW SPEED TEST"
    CabrilloName = "K1USNSST"
    Mode = "CW"  # CW SSB BOTH RTTY
    EXCHANGE_HINT = "Name + SPC"
    DupeType = 2  # once per band
    Bands = (1.8, 3.5, 7, 14, 21, 28)
    SupportsFT8 = True
    SendsRTCScore = True
    # The reports are hidden; only the two exchange fields are shown.
    EntryWindowInfo = ("NameText", 855, "SectText", 600)
    QsoErrorString = "NameText_Any_not_Empty, SectText_Any_not_Empty"
    FrameText = ("Name", "SPC")
    AccessibleNames = (
        "Name",
        "SPC",
    )
    LogInfo = [
        "YYYY-MM-DD HH:MM:SS",
        "Call",
        "Freq",
        "Name",
        "Sect",
        "M1",
        "PTS",
    ]
    PointsPerContact = 1
    # Each state/province/country once per band.
    NumMults = 1
    Multiplier1Name = "SPC"
    MultSqlString = "Sect"
    IsMult1Per = 1

    def mult_sql(self, slot):
        """The section as SQL, dropping the "DX" a non-W/VE station sends."""
        if slot == 1:
            return "CASE WHEN Sect != 'DX' THEN Sect END"
        return super().mult_sql(slot)

    def mult_value(self, slot, contact):
        """The state/province/country; "DX" is not one."""
        if slot == 1:
            sect = contact.get("Sect", "")
            return sect if sect and sect != "DX" else None
        return super().mult_value(slot, contact)

    def set_contact_vars(self, contact, entry):
        """The name and state/province/country, and the multiplier mark."""
        contact["SNT"] = self.report_default()
        contact["RCV"] = self.report_default()
        contact["Name"] = entry.fields.NameText.text().upper()
        contact["Sect"] = entry.fields.SectText.text()

    def after_recalculate_mults(self):
        """Refresh the log window after a rescore."""
        cmd = {"cmd": "UPDATELOG"}
        if self.parent.log_window:
            self.parent.log_window.msg_from_main(cmd)

    def cabrillo_qso_line(self, contact):
        """The SST line: the sent exchange, then their name and SPC."""
        the_date_and_time = contact.get("TS", "")
        loggeddate = the_date_and_time[:10]
        loggedtime = the_date_and_time[11:13] + the_date_and_time[14:16]
        frequency = str(round(contact.get("Freq", "0"))).rjust(5)
        return (
            f"QSO: {frequency} {self.cabrillo_mode(contact.get('Mode', ''))} "
            f"{loggeddate} {loggedtime} "
            f"{contact.get('StationPrefix', '').ljust(13)} "
            f"{str(contact.get('SentNr', '')).upper()} "
            f"{contact.get('Call', '').ljust(13)} "
            f"{str(contact.get('Name', '')).ljust(11)} "
            f"{str(contact.get('Sect', '')).ljust(5)}"
        )

    def ft8_handler(self, entry, the_packet: dict):
        """Process a logged QSO packet from WSJT-X or FlDigi."""
        their_name = the_packet.get("NAME", "").upper()
        their_spc = (
            the_packet.get("STATE", "") or the_packet.get("SRX_STRING", "") or "DX"
        ).upper()
        entry.callsign.setText(the_packet.get("CALL", ""))
        entry.fields.NameText.setText(their_name)
        entry.fields.SectText.setText(their_spc)
        entry.contact["Call"] = the_packet.get("CALL", "")
        entry.contact["SNT"] = self.report_default()
        entry.contact["RCV"] = self.report_default()
        entry.contact["Name"] = their_name
        entry.contact["Sect"] = their_spc
        entry.contact["Mode"] = the_packet.get("MODE", "ERR")
        entry.contact["Freq"] = round(float(the_packet.get("FREQ", "0.0")) * 1000, 2)
        entry.contact["QSXFreq"] = round(float(the_packet.get("FREQ", "0.0")) * 1000, 2)
        entry.contact["Band"] = get_logged_band(
            str(int(float(the_packet.get("FREQ", "0.0")) * 1000000))
        )
        entry.save_contact()

    def populate_history_info_line(self, entry):
        """Show the call history entry for the callsign being typed."""
        parent = self.parent
        result = parent.database.fetch_call_history(entry.callsign.text())
        if result:
            entry.history_info.setText(
                f"{result.get('Call', '')}, {result.get('Name', '')}, "
                f"{result.get('Exch1', '')}, {result.get('UserText', '...')}"
            )
        else:
            entry.history_info.setText("")

    def check_call_history(self, entry):
        """Fill the exchange from the call history file, if it has one."""
        parent = self.parent
        result = parent.database.fetch_call_history(entry.callsign.text())
        if result:
            entry.history_info.setText(f"{result.get('UserText', '')}")
            if entry.fields.NameText.text() == "":
                entry.fields.NameText.setText(f"{result.get('Name', '')}")
            if entry.fields.SectText.text() == "":
                entry.fields.SectText.setText(f"{result.get('Exch1', '')}")
