"""ES OPEN HF Championship

Find rules at: https://erau.ee/images/LL/ES-Open_rules.pdf

A four-hour contest worked in four 60-minute periods: a station may be worked
again in each new period.  CW is worth 2 points and phone 1, and an Estonian
station can work everyone while a foreign entrant scores only Estonian
stations.  The multiplier is each Estonian call area -- the third character of
the worked station's WPX prefix -- once per band and mode, excluding the
operator's own area.

Only the parts that differ from :mod:`not1mm.lib.contest` are here.
"""

from not1mm.lib.contest import ContestBase, period_dupe_check, period_key
from not1mm.lib.fields import DEFAULT_ENTRY_WINDOW
from not1mm.lib.ham_utility import calculate_wpx_prefix
from not1mm.lib.modes import normalize_mode


class Contest(ContestBase):
    """ES OPEN HF Championship."""

    DisplayName = "ES OPEN"
    CabrilloName = "ES-OPEN-HF"
    Mode = "BOTH"  # CW SSB BOTH RTTY
    EXCHANGE_HINT = "#"
    DupeType = 5  # a call again in each hour
    PeriodMinutes = 60
    LogInfo = [
        "YYYY-MM-DD HH:MM:SS",
        "Call",
        "Freq",
        "Mode",
        "Snt",
        "Rcv",
        "SentNr",
        "RcvNr",
        "PTS",
    ]
    # The reports, our serial and their serial.
    EntryWindowInfo = DEFAULT_ENTRY_WINDOW
    FrameText = ("SNT", "RCV", "Sent", "SN")
    AccessibleNames = ("", "", "Sent", "SN")
    # Each Estonian call area once per band and mode.
    NumMults = 1
    Multiplier1Name = "WPXPrefix"
    MultSqlString = "WPXPrefix"
    IsMult1Per = 3

    def specific_contest_check_dupe(self, call: str, contact=None, entry=None) -> dict:
        """A call per band and mode in each 60-minute period of the 4 hours."""
        return period_dupe_check(
            self.parent,
            call,
            self.PeriodMinutes,
            contact=contact,
            anchor=self.PeriodAnchor,
            entry=entry,
        )

    def _is_es(self, prefix: str) -> bool:
        """True when the country prefix belongs to an Estonian station."""
        return prefix == "ES"

    def points(self, contact):
        """CW is worth 2 points, phone 1; a foreign entrant scores Estonians."""
        if not self._is_es(
            self.station_info.get("CountryPrefix", "")
        ) and not self._is_es(contact.get("CountryPrefix", "")):
            return 0
        mode = normalize_mode(contact.get("Mode", ""))
        if mode in ("SSB", "AM", "FM"):
            return 1
        if mode == "CW":
            return 2
        return 0

    def mult_value(self, slot, contact):
        """The Estonian call area, from the third character of the prefix."""
        if slot == 1:
            if contact.get("CountryPrefix", "") != "ES":
                return None
            prefix = str(contact.get("WPXPrefix", "") or "")
            if not prefix:
                return None
            if prefix == calculate_wpx_prefix(self.station_info.get("Call", "")):
                return None
            return prefix[2:3]
        return super().mult_value(slot, contact)

    def mult_sql(self, slot):
        """The same key as SQL, for counting the log."""
        if slot == 1:
            own = calculate_wpx_prefix(self.station_info.get("Call", ""))
            return (
                "CASE WHEN CountryPrefix = 'ES' AND WPXPrefix <> "
                f"'{own}' THEN substr(WPXPrefix, 3, 1) END"
            )
        return super().mult_sql(slot)

    def set_contact_vars(self, contact, entry):
        """The reports and the exchange; this contest marks no multipliers."""
        contact["SNT"] = entry.fields.SNTText.text()
        contact["RCV"] = entry.fields.RCVText.text()
        contact["SentNr"] = entry.fields.SntNrText.text()
        contact["NR"] = entry.fields.RcvNrText.text()
        contact["MiscText"] = period_key(contact.get("TS", ""), self.PeriodMinutes)

    def mark_multipliers(self, contact, info):
        """This contest marks no IsMultiplier flags; the score counts from the log."""
        super().mark_multipliers(contact, info)
        contact["IsMultiplier1"] = 0
        contact["IsMultiplier2"] = 0
        contact["IsMultiplier3"] = 0

    def recalculate_mults(self):
        """Fill the call prefixes the multiplier and the ES filter read.

        The importer writes the country prefix; the WPX prefix is derived from
        the call.  It marks no ``IsMultiplierN``: the column is not in this
        contest's log and the score counts from the log.
        """
        parent = self.parent
        for contact in parent.database.fetch_all_contacts_asc():
            contact["MiscText"] = period_key(contact.get("TS", ""), self.PeriodMinutes)
            contact["WPXPrefix"] = calculate_wpx_prefix(contact.get("Call", ""))
            parent.database.change_contact(contact)
