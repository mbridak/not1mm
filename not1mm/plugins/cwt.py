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
    EntryWindowInfo = ("NameText", 855, "Exchange1Text", 615)
    QsoErrorString = "NameText_Any_not_Empty, Exchange1Text_Any_not_Empty"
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
        "Name",
        "Exchange1",
        "M1",
        "PTS",
    ]
    PointsPerContact = 1
    # Each callsign once for the contest.
    NumMults = 1
    Multiplier1Name = "Calls"
    MultSqlString = "CallSign"
    IsMult1Per = 4

    def ft8_handler(self, entry, the_packet: dict):
        """Process a logged QSO packet from WSJT-X or FlDigi."""
        their_name = the_packet.get("NAME", "").upper()
        their_nr = (
            the_packet.get("SRX_STRING", "") or the_packet.get("SRX", "")
        ).upper()
        entry.callsign.setText(the_packet.get("CALL", ""))
        entry.fields.NameText.setText(their_name)
        entry.fields.Exchange1Text.setText(their_nr)
        entry.contact["Call"] = the_packet.get("CALL", "")
        entry.contact["SNT"] = self.report_default()
        entry.contact["RCV"] = self.report_default()
        entry.contact["Name"] = their_name
        entry.contact["Exchange1"] = their_nr
        entry.contact["Mode"] = the_packet.get("MODE", "ERR")
        entry.contact["Freq"] = round(float(the_packet.get("FREQ", "0.0")) * 1000, 2)
        entry.contact["QSXFreq"] = round(float(the_packet.get("FREQ", "0.0")) * 1000, 2)
        entry.contact["Band"] = get_logged_band(
            str(int(float(the_packet.get("FREQ", "0.0")) * 1000000))
        )
        entry.save_contact()

    def cabrillo_qso_line(self, contact):
        """The CW-OPS line: the received member number/state is Exchange1."""
        the_date_and_time = contact.get("TS", "")
        loggeddate = the_date_and_time[:10]
        loggedtime = the_date_and_time[11:13] + the_date_and_time[14:16]
        frequency = str(round(contact.get("Freq", "0"))).rjust(5)
        received = " ".join(
            str(part)
            for part in (contact.get("Name", ""), contact.get("Exchange1", ""))
            if part
        )
        return (
            f"QSO: {frequency} {self.cabrillo_mode(contact.get('Mode', ''))} "
            f"{loggeddate} {loggedtime} "
            f"{contact.get('StationPrefix', '').ljust(13)} "
            f"{str(contact.get('SNT', '')).ljust(3)} "
            f"{str(contact.get('SentNr', '')).ljust(6)} "
            f"{contact.get('Call', '').ljust(13)} "
            f"{str(contact.get('RCV', '')).ljust(3)} "
            f"{received.ljust(6)}"
        )
