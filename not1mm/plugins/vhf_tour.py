"""VHF/UHF/SHF contest with one-hour tour periods (VHF-TOUR)

The scoring and exchange follow the SRR Field Day rules in
:mod:`not1mm.plugins.fd_srr`; the difference is that a station may be worked
once per band in each UTC hour, so every hour is its own tour.  No public
rules page for this exact format was found; the implemented rule is the one
in :meth:`Contest.specific_contest_check_dupe`.
"""

import datetime
from decimal import Decimal
from not1mm.lib.contest import period_key
from not1mm.lib.ham_utility import distance, khz2banddef
from not1mm.plugins.fd_srr import Contest as FdSrrContest, get_band_mult


class Contest(FdSrrContest):
    """VHF/UHF/SHF contest with 1-hour tour periods (same callsign allowed once per band per UTC hour)."""

    DisplayName = "VHF-TOUR"
    CabrilloName = "VHF-TOUR"
    EdiName = "VHF-TOUR"
    # VHF/SHF contest logic
    DupeType = 5
    PeriodMinutes = 60

    def set_contact_vars(self, contact, entry):
        super().set_contact_vars(contact, entry)
        contact["MiscText"] = period_key(contact.get("TS", ""), self.PeriodMinutes)

    def specific_contest_check_dupe(self, call: str, contact=None, entry=None) -> dict:
        """True if the call was worked on this band in the same UTC hour."""
        parent = self.parent
        contact = contact or (entry.contact if entry is not None else {})
        call_clean = str(call or "").strip().upper()
        if not call_clean:
            return {"isdupe": False}

        band_str = str(contact.get("Band", "") or "")
        ts = str(contact.get("TS", "") or "")
        if not ts:
            ts = datetime.datetime.now(datetime.timezone.utc).strftime(
                "%Y-%m-%d %H:%M:%S"
            )
        hour_key = period_key(ts, self.PeriodMinutes)

        res = parent.database.exec_sql(
            "select count(*) as cnt from dxlog where ContestNR = ? and Call = ? "
            "and Band = ? and MiscText = ?;",
            (parent.database.current_contest, call_clean, band_str, hour_key),
        )
        return {"isdupe": bool(res and int(res.get("cnt", 0)) > 0)}

    def recalculate_mults(self):
        """Rescore contacts with 1-hour tour periods."""
        parent = self.parent
        seen_in_hour = set()
        for contact in parent.database.fetch_all_contacts_asc():
            call = str(contact.get("Call", "") or "").upper()
            freq_val = contact.get("Freq", 0)
            bdef = khz2banddef(Decimal(str(freq_val))) if freq_val else None
            band = bdef.name if bdef else str(contact.get("Band", "") or "")
            hour_key = period_key(contact.get("TS", ""), self.PeriodMinutes)
            contact["MiscText"] = hour_key
            dupe_key = (call, band, hour_key)

            their_grid = str(contact.get("Exchange1", "") or "").upper()
            pts = 0
            if dupe_key not in seen_in_hour and their_grid:
                seen_in_hour.add(dupe_key)
                km = distance(parent.station.get("GridSquare", ""), their_grid)
                pts = int(round(km) * get_band_mult(band))

            contact["Points"] = pts
            parent.database.change_contact(contact)
        if hasattr(self, "after_recalculate_mults"):
            self.after_recalculate_mults()
