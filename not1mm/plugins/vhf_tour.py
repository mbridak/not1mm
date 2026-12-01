"""VHF/UHF/SHF contest with 1-hour tour periods (VHF-TOUR)"""

import datetime
from decimal import Decimal
from not1mm.lib.ham_utility import distance, khz2banddef
from not1mm.plugins.fd_srr import Contest as FdSrrContest, get_band_mult


class Contest(FdSrrContest):
    """VHF/UHF/SHF contest with 1-hour tour periods (same callsign allowed once per band per UTC hour)."""

    DisplayName = "VHF-TOUR"
    CabrilloName = "VHF-TOUR"
    # VHF/SHF contest logic
    DupeType = 5

    def specific_contest_check_dupe(self, call: str, band, mode: str) -> bool:
        """Return True if the callsign has already been worked on this band within the current UTC hour."""
        parent = self.parent
        call_clean = str(call or "").strip().upper()
        if not call_clean:
            return False

        band_str = str(band or "")
        ts = str(parent.contact.get("TS", "") or "")
        if len(ts) < 13:
            ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        hour_prefix = ts[:13]

        res = parent.database.exec_sql(
            "select count(*) as cnt from dxlog where ContestNR = ? and Call = ? and Band = ? and TS like ?;",
            (parent.database.current_contest, call_clean, band_str, f"{hour_prefix}%"),
        )
        return bool(res and int(res.get("cnt", 0)) > 0)

    def recalculate_mults(self):
        """Rescore contacts with 1-hour tour periods."""
        parent = self.parent
        seen_in_hour = set()
        for contact in parent.database.fetch_all_contacts_asc():
            call = str(contact.get("Call", "") or "").upper()
            freq_val = contact.get("Freq", 0)
            bdef = khz2banddef(Decimal(str(freq_val))) if freq_val else None
            band = bdef.name if bdef else str(contact.get("Band", "") or "")
            hour_key = str(contact.get("TS", "") or "")[:13]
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
