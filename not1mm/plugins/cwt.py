"""CWT plugin

Find rules at: https://cwops.org/cwops-tests/

160-10m, once per band.  The exchange is the member's name and their member
number (or "CWA" for a non-member); each callsign worked is a multiplier once
for the contest.
"""

import logging

from not1mm.lib.contest import ContestBase
from not1mm.lib.ham_utility import get_logged_band

logger = logging.getLogger(__name__)


class Contest(ContestBase):
    """CWops Test (CWT)."""

    DisplayName = "CWT"
    CabrilloName = "CW-OPS"
    Mode = "CW"  # CW SSB BOTH RTTY
    EXCHANGE_HINT = "Name + Member No./'CWA'"
    DupeType = 2  # once per band
    Bands = (1.8, 3.5, 7, 14, 21, 28)
    SupportsFT8 = True
    SendsRTCScore = True
    # The reports are hidden; only the two exchange fields are shown.
    EntryWindowInfo = ("NameText", 855, "RcvNrText", 625)
    QsoErrorString = "NameText_Any_not_Empty, RcvNrText_Any_not_Empty"
    FrameText = ("Name", "Number or State")
    AccessibleNames = (
        "Name",
        "Number or State",
    )
    LogInfo = [
        "YYYY-MM-DD HH:MM:SS",
        "Call",
        "Freq",
        "Snt",
        "Rcv",
        "SentNr",
        "RcvNr",
        "M1",
        "PTS",
    ]
    PointsPerContact = 1
    # Each callsign once for the contest.
    NumMults = 1
    Multiplier1Name = "Calls"
    MultSqlString = "CallSign"
    IsMult1Per = 4

    def set_contact_vars(self, contact, entry):
        """The member's name and number; the sent exchange is a setting."""
        contact["SNT"] = self.report_default()
        contact["RCV"] = self.report_default()
        contact["Name"] = entry.fields.NameText.text().upper()
        contact["NR"] = (
            entry.fields.NameText.text().upper() + " " + entry.fields.RcvNrText.text()
        )

    def prefill_contact(self, call, band=None, mode=None, fields=None, entry=None):
        """Recall the name and number from an earlier CWT QSO."""
        parts = str(fields.get("NR", "") or "").upper().split()
        if len(parts) != 2:
            return {"Name": "", "NR": ""}
        return {"Name": parts[0], "NR": parts[1]}

    def ft8_handler(self, entry, the_packet: dict):
        """Process a logged QSO packet from WSJT-X or FlDigi."""
        their_name = the_packet.get("NAME", "").upper()
        their_nr = (
            the_packet.get("SRX_STRING", "") or the_packet.get("SRX", "")
        ).upper()
        entry.callsign.setText(the_packet.get("CALL", ""))
        entry.fields.NameText.setText(their_name)
        entry.fields.RcvNrText.setText(their_nr)
        entry.contact["Call"] = the_packet.get("CALL", "")
        entry.contact["SNT"] = self.report_default()
        entry.contact["RCV"] = self.report_default()
        entry.contact["Name"] = their_name
        entry.contact["NR"] = f"{their_name} {their_nr}"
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
            if entry.fields.RcvNrText.text() == "":
                entry.fields.RcvNrText.setText(f"{result.get('Exch1', '')}")
