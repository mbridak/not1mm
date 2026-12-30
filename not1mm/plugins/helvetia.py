"""Helvetia Contest

Find rules at: https://www.uska.ch/contests/concours-helvetia/

160-10m, once per band and mode.  An HB station sends a two-letter canton and
everyone else a serial number.  A Swiss contact is worth 10 points, one on the
same continent 1 and another continent 3.  Each canton and each DXCC country
counts once per band.

Only the parts that differ from :mod:`not1mm.lib.contest` are here.
"""

from not1mm.lib.contest import ContestBase
from not1mm.lib.fields import DEFAULT_ENTRY_WINDOW

# The cantons an HB station may send.
CANTONS = (
    "AG",
    "AI",
    "AR",
    "BE",
    "BL",
    "BS",
    "CH",
    "FR",
    "GE",
    "GL",
    "GR",
    "JU",
    "LU",
    "NE",
    "NW",
    "OW",
    "SG",
    "SH",
    "SO",
    "SZ",
    "TG",
    "TI",
    "UR",
    "VD",
    "VS",
    "ZG",
    "ZH",
)

_CANTON_LIST = ", ".join(f"'{canton}'" for canton in CANTONS)


class Contest(ContestBase):
    """Helvetia Contest."""

    DisplayName = "HELVETIA"
    CabrilloName = "HELVETIA"
    Mode = "BOTH"  # CW SSB BOTH RTTY
    PointsRules = "HB, 10, SameContinent, 1, OtherContinent, 3"
    EXCHANGE_HINT = "Canton or #"
    DupeType = 3  # once per band and mode
    Bands = (1.8, 3.5, 7, 14, 21, 28)
    LogInfo = [
        "YYYY-MM-DD HH:MM:SS",
        "Call",
        "Freq",
        "Mode",
        "Snt",
        "Rcv",
        "SentNr",
        "RcvNr",
        "M1",
        "M2",
        "PTS",
    ]
    # The reports, our canton or serial and theirs.
    EntryWindowInfo = DEFAULT_ENTRY_WINDOW
    FrameText = ("SNT", "RCV", "Sent", "Canton/SN")
    AccessibleNames = ("", "", "Sent", "Canton or SN")
    # Each canton and each DXCC country once per band.
    NumMults = 2
    Multiplier1Name = "NR"
    MultSqlString = "NR"
    IsMult1Per = 1
    Multiplier2Name = "CountryPrefix"
    MultSqlString2 = "CountryPrefix"
    IsMult2Per = 1
    SendsRTCScore = True

    def mult_value(self, slot, contact):
        """The canton when an HB station sent one; the country is a column."""
        if slot == 1:
            canton = contact.get("NR")
            if contact.get("CountryPrefix") == "HB" and isinstance(canton, str):
                canton = canton.strip().upper()
                if canton in CANTONS:
                    return canton
            return None
        return super().mult_value(slot, contact)

    def mult_sql(self, slot):
        """The same canton key as SQL; a serial or partial code is not one."""
        if slot == 1:
            return (
                "CASE WHEN CountryPrefix = 'HB' AND typeof(NR) = 'text' "
                f"AND upper(trim(NR)) IN ({_CANTON_LIST}) "
                "THEN upper(trim(NR)) END"
            )
        return super().mult_sql(slot)

    def after_recalculate_mults(self):
        """Refresh the log window after a rescore."""
        if self.parent.log_window:
            self.parent.log_window.msg_from_main({"cmd": "UPDATELOG"})

    def populate_history_info_line(self, entry):
        """Show history info if available."""
        parent = self.parent
        result = parent.database.fetch_call_history(entry.callsign.text())
        if result:
            entry.history_info.setText(
                f"{result.get('Call', '')}, {result.get('Exch1', '')}, "
                f"{result.get('UserText', '...')}"
            )
        else:
            entry.history_info.setText("")

    def check_call_history(self, entry):
        """Prefill the received exchange from the call history file."""
        parent = self.parent
        result = parent.database.fetch_call_history(entry.callsign.text())
        if result:
            entry.history_info.setText(f"{result.get('UserText', '')}")
            if entry.fields.RcvNrText.text() == "":
                entry.fields.RcvNrText.setText(f"{result.get('Exch1', '')}")
