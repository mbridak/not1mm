"""TTC - Tuesday's Telegraphy Contest

Find rules at: https://spcwc.pl/ttc/rules/en

80m and 40m, CW, one 60-minute round on Tuesday evenings split into four
15-minute stages (19:30, 19:45, 20:00 and 20:15 UTC).  The exchange is the RST
and a serial that runs continuously through the round, whatever the band or
stage.  A station may be worked again on each band in each new stage.

Every valid contact is one point and each callsign worked is a multiplier once
for the whole round, so the score is the valid contacts times the callsigns.

Only the parts that differ from :mod:`not1mm.lib.contest` are here.
"""

from not1mm.lib.contest import ContestBase, period_dupe_check, period_key
from not1mm.lib.fields import DEFAULT_ENTRY_WINDOW


class Contest(ContestBase):
    """TTC - Tuesday's Telegraphy Contest."""

    DisplayName = "TTC - Tuesday's Telegraphy Contest"
    CabrilloName = "TTC-SPCWC"
    Mode = "CW"  # CW SSB BOTH RTTY
    EXCHANGE_HINT = "#"
    SOAPBOX_HINT = """The contest call is TEST TTC. The serial runs continuously
through the round, and a station may be worked again on each band in each
15-minute stage."""
    # The next serial, offered in the sent-number box.
    DefaultContestExchange = "#"
    DupeType = 5  # a call again on each band in each 15-minute stage
    PeriodMinutes = 15  # the stages start at 19:30, so midnight blocks line up
    Bands = (3.5, 7.0)
    SendsRTCScore = True
    # The reports and the received serial; the sent serial is the running one.
    EntryWindowInfo = DEFAULT_ENTRY_WINDOW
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
        "PTS",
    ]
    PointsPerContact = 1
    # Each callsign once for the round, whatever the band or the stage.
    NumMults = 1
    Multiplier1Name = "Calls"
    MultSqlString = "CallSign"
    IsMult1Per = 4

    def specific_contest_check_dupe(self, call: str, contact=None, entry=None) -> dict:
        """A call is a dupe only on its band inside the same 15-minute stage."""
        return period_dupe_check(
            self.parent,
            call,
            self.PeriodMinutes,
            contact=contact,
            anchor=self.PeriodAnchor,
            entry=entry,
        )

    def set_contact_vars(self, contact, entry):
        """Note which stage the contact was made in, then log it normally."""
        contact["MiscText"] = period_key(contact.get("TS", ""), self.PeriodMinutes)
        super().set_contact_vars(contact, entry)

    def show_qso(self):
        """The valid contacts: a stage dupe is not one and is worth no points."""
        result = self.parent.database.exec_sql(
            "select count(*) as qsos from dxlog where ContestNr = ? and Points > 0;",
            (self.parent.pref.get("contest", "0"),),
        )
        return int(result.get("qsos", 0)) if result else 0

    def recalculate_mults(self):
        """Rescore an imported log: stages, points and the unique calls.

        The stage key is not in the ADIF file, so it is worked out from the
        timestamp; the duplicate and the ``Points`` column follow from it.
        """
        parent = self.parent
        seen_stages = set()
        seen_calls = set()
        for contact in parent.database.fetch_all_contacts_asc():
            contact["MiscText"] = period_key(contact.get("TS", ""), self.PeriodMinutes)
            stage = (
                str(contact.get("Call", "")).upper(),
                str(contact.get("Band", "")),
                contact.get("Mode", ""),
                contact["MiscText"],
            )
            is_dupe = stage in seen_stages
            seen_stages.add(stage)
            contact["Points"] = 0 if is_dupe else self.points(contact)
            call = str(contact.get("Call", "")).upper()
            contact["IsMultiplier1"] = 0 if call in seen_calls else 1
            seen_calls.add(call)
            parent.database.change_contact(contact)

    def cabrillo_qso_line(self, contact):
        """The serial numbers are printed three digits wide, as the rules say."""
        the_date_and_time = contact.get("TS", "")
        loggeddate = the_date_and_time[:10]
        loggedtime = the_date_and_time[11:13] + the_date_and_time[14:16]
        frequency = str(round(contact.get("Freq", "0"))).rjust(5)
        return (
            f"QSO: {frequency} {self.cabrillo_mode(contact.get('Mode', ''))} "
            f"{loggeddate} {loggedtime} "
            f"{contact.get('StationPrefix', '').ljust(13)} "
            f"{str(contact.get('SNT', '')).ljust(3)} "
            f"{str(contact.get('SentNr', '0')).rjust(3, '0').ljust(6)} "
            f"{contact.get('Call', '').ljust(13)} "
            f"{str(contact.get('RCV', '')).ljust(3)} "
            f"{str(contact.get('NR', '0')).rjust(3, '0').ljust(6)}"
        )
