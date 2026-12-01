import os
from collections import defaultdict
"""NAC VHF

Find rules at: https://www.darc.de/der-club/referate/conteste/ukw/

The Nordic Activity Contest on 50 MHz and above, once per contest.  A contact
scores one point per kilometre between the two stations, multiplied by the
GHz factor of the band on 2.3 GHz and above, and 500 points more for the first
contact in each large (four-character) square.  The multiplier display is the
number of large squares worked, but the score is the sum of the points, so it
is not multiplied by them.  The log is EDI.

Only the parts that differ from :mod:`not1mm.lib.contest` are here.
"""

from PyQt6 import QtWidgets

from not1mm.lib.contest import ContestBase
from not1mm.lib.fields import DEFAULT_ENTRY_WINDOW
from decimal import Decimal
from not1mm.lib.ham_utility import distance, khz2banddef
from not1mm.lib.plugin_common import gen_edi

# GHz multiplier for the microwave section (2.3 GHz and above)
# Keys match the not1mm BandCategory dropdown values (new_contest.ui).
GHZ_MULT = {
    "2.3G": 2,
    "3.4G": 3,
    "5.7G": 4,
    "10G": 5,
    "24G": 6,
    "47G": 7,
}

BAND_MULT = {"2m": 1, "70cm": 2, "23cm": 4, "13cm": 6, "9cm": 6, "6cm": 6, "3cm": 6}
def get_band_mult(b): return BAND_MULT.get(str(b or ""), 1)



def large_square(grid):
    """Return the 4-character large square (e.g. JO49) from a 6-character locator."""
    if not grid or len(grid) < 4:
        return ""
    return grid[:4].upper()


def bandinMHz(band):
    switch = {
        "ALL": "ALL",
        "160M": "1,8 MHz",
        "80M": "3,5 MHz",
        "40M": "7 MHz",
        "20M": "14 MHz",
        "15M": "21 MHz",
        "10M": "28 MHz",
        "6M": "50 MHz",
        "2M": "144 MHz",
        "222": "222 MHz",
        "432": "432 MHz",
        "902": "902 MHz",
        "1.2G": "1,3 GHz",
        "2.3G": "2,3 GHz",
        "3.4G": "3,4 GHz",
        "5.7G": "5,7 GHz",
        "10G": "10 GHz",
        "24G": "24 GHz",
        "47G": "47 GHz",
        "75G": "75 GHz",
        "119G": "119 GHz",
        "142G": "142 GHz",
        "241G": "241 GHz",
    }
    # For any band not explicitly mapped (e.g. ALL, LIGHT, VHF-3-BAND,
    # VHF-FM-ONLY) fall back to the band string itself rather than
    # emitting a bogus literal.
    return switch.get(band, band or "ALL")


def ghz_multiplier(parent):
    """Return the GHZ multiplier for the current band (1 for bands <= 1296 MHz)."""
    return GHZ_MULT.get(str(parent.contest_settings.get("BandCategory", "")), 1)


def bonus_for_square(parent):
    """Return 500 if the current QSO's large square is new in this contest, else 0.

    A large square is 'new' if it does not appear in any already-logged contact.
    """
    _grid = parent.contact.get("Exchange1", "").upper()
    _square = large_square(_grid)
    if not _square:
        return 0

    existing = parent.database.exec_sql(
        "select count(*) as cnt from dxlog where ContestNR = ? and Exchange1 like ?;",
        (parent.database.current_contest, f"{_square}%"),
    )
    if existing and int(existing.get("cnt", 0)) > 0:
        return 0
    return LARGE_SQUARE_BONUS


class Contest(ContestBase):
    """NAC VHF."""

    DisplayName = "FD-SRR"
    CabrilloName = "FD-SRR"
    Mode = "ALL"  # CW SSB BOTH RTTY
    EXCHANGE_HINT = "# + 6char grid"
    # Rule 4: "Each station counts only once per test."
    DupeType = 2
    WritesEDI = True
    # 50 MHz and above; the GHz factor starts at 2.3 GHz (see GHZ_MULT).
    Bands = (144, 432, 1296, 2300, 5650, 10000)
    # The received exchange is "# grid", so a space is part of it; the label
    # follows what was typed (see parse_exchange).
    SpaceKeepsFocus = ("RcvNrText",)
    call_parse_exchange_on_edit = True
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
    EntryWindowInfo = DEFAULT_ENTRY_WINDOW
    QsoErrorString = "SntNrText_Any_not_Empty, RcvNrText_Any_not_Empty"
    FrameText = ("SNT", "RCV", "SentNR", "# Grid")
    AccessibleNames = ("RST Sent", "", "Sent Number", "Gridsquare")

    def init_contest(self):
        super().init_contest()
        parent = self.parent
        def per_band_serial():
            band = str(parent.contact.get("Band", "") or "")
            if not band and parent.radio_state.get("vfoa"):
                bd = khz2banddef(Decimal(str(parent.radio_state["vfoa"])) / Decimal("1000"))
                band = bd.name if bd else ""
            sql = "select count(*) + 1 as serial_nr from DXLOG where ContestNR = ? and Band = ?;" if band else "select count(*) + 1 as serial_nr from DXLOG where ContestNR = ?;"
            args = (parent.database.current_contest, band) if band else (parent.database.current_contest,)
            return parent.database.exec_sql(sql, args) or {"serial_nr": 1}
        parent.database.get_serial = per_band_serial

    def reset_label(self):
        """Put the exchange label back after the field is cleared."""
        self.parent.exch_label.setText(
            QtWidgets.QApplication.translate("ContestPlugin", "# Grid")
        )

    def parse_exchange(self):
        """Parse the typed exchange into the serial and the 6-character grid."""
        parent = self.parent
        exchange = parent.fields.RcvNrText.text().upper()
        sn = ""
        grid = ""
        for token in exchange.split():
            if token.isdigit():
                if sn == "":
                    sn = token
                continue
            if token.isalnum():
                if len(token) == 6:
                    grid = token
                continue
        parent.exch_label.setText(f"Sn:{sn} Grid:{grid}")
        return (sn, grid)

    def set_contact_vars(self):
        """The typed "# grid" is split into the serial and the locator."""
        parent = self.parent
        sn, grid = self.parse_exchange()
        parent.contact["SNT"] = parent.fields.SNTText.text()
        parent.contact["RCV"] = parent.fields.RCVText.text()
        parent.contact["SentNr"] = parent.fields.SntNrText.text()
        parent.contact["NR"] = sn
        parent.contact["Exchange1"] = grid

    def points(self):
        parent = self.parent
        if parent.contact_is_dupe > 0:
            return 0
        their_grid = str(parent.contact.get("Exchange1", "") or "").upper()
        if not their_grid:
            return 0
        km = distance(parent.station.get("GridSquare", ""), their_grid)
        return int(round(km) * get_band_mult(parent.contact.get("Band", "")))

    def show_mults(self):
        """The number of distinct large squares worked.

        There is no multiplied score here -- the points are the sum of the
        contacts -- so this is only what the score display shows.
        """
        squares = set()
        for contact in self.parent.database.fetch_all_contacts_asc():
            square = large_square(contact.get("Exchange1", ""))
            if square:
                squares.add(square)
        return len(squares)

    def cabrillo_qso_line(self, contact):
        """The locator is a field of its own in this contest's log."""
        the_date_and_time = contact.get("TS", "")
        loggeddate = the_date_and_time[:10]
        loggedtime = the_date_and_time[11:13] + the_date_and_time[14:16]
        frequency = str(round(contact.get("Freq", "0"))).rjust(5)
        return (
            f"QSO: {frequency} {self.cabrillo_mode(contact.get('Mode', ''))} "
            f"{loggeddate} {loggedtime} "
            f"{contact.get('StationPrefix', '').ljust(13)} "
            f"{str(contact.get('SNT', '')).ljust(3)} "
            f"{str(contact.get('SentNr', '')).upper().ljust(6)} "
            f"{contact.get('Call', '').ljust(13)} "
            f"{str(contact.get('RCV', '')).ljust(3)} "
            f"{str(contact.get('NR', '')).ljust(6)} "
            f"{str(contact.get('Exchange1', '')).ljust(6)}"
        )

    def after_recalculate_mults(self):
        if getattr(self.parent, "log_window", None):
            self.parent.log_window.msg_from_main({"cmd": "UPDATELOG"})

    def recalculate_mults(self):
        parent = self.parent
        my_grid = str(parent.station.get("GridSquare", "") or "").upper()
        seen = set()
        for contact in parent.database.fetch_all_contacts_asc():
            call = str(contact.get("Call", "") or "").strip().upper()
            their_grid = str(contact.get("Exchange1", "") or "").strip().upper()
            fv = contact.get("Freq", 0)
            bd = khz2banddef(Decimal(str(fv))) if fv else None
            band = bd.name if bd else str(contact.get("Band", "") or "")
            key = (call, band)
            pts = 0
            if key not in seen and their_grid and my_grid:
                seen.add(key)
                pts = int(round(distance(my_grid, their_grid)) * get_band_mult(band))
            contact["Points"] = pts
            parent.database.change_contact(contact)
        self.after_recalculate_mults()

    def edi(self):
        parent = self.parent
        all_qso = parent.database.fetch_all_contacts_asc()
        if not all_qso:
            parent.show_message_box("The log is empty.")
            return
        out_dir = QtWidgets.QFileDialog.getExistingDirectory(parent, "Select output folder for EDI files", os.path.expanduser("~"))
        if not out_dir:
            return
        b_names = {"2m": "144 MHz", "70cm": "432 MHz", "23cm": "1,3 GHz", "13cm": "2,3 GHz", "6cm": "5,7 GHz", "3cm": "10 GHz"}
        f_tags = {"2m": "144MHz", "70cm": "432MHz", "23cm": "1.3GHz", "13cm": "2.3GHz", "6cm": "5.7GHz", "3cm": "10GHz"}
        m_codes = {"SSB": 1, "LSB": 1, "USB": 1, "PH": 1, "CW": 2, "CWL": 2, "CWU": 2, "CW-L": 2, "CW-U": 2, "CWR": 2, "AM": 5, "FM": 6, "FM-N": 6, "NFM": 6, "RTTY": 7}
        by_band = defaultdict(list)
        for q in all_qso:
            fv = q.get("Freq", 0)
            bd = khz2banddef(Decimal(str(fv))) if fv else None
            by_band[bd.name if bd else str(q.get("Band", "unknown"))].append(q)
        call_tag = parent.station.get("Call", "").upper().replace("/", "-")
        my_grid = str(parent.station.get("GridSquare", "") or "").upper()
        saved = []
        for band, qs in by_band.items():
            pband, ftag, mult = b_names.get(band, band), f_tags.get(band, band), get_band_mult(band)
            d1 = qs[0].get("TS", "")[:10].replace("-", "")
            d2 = qs[-1].get("TS", "")[:10].replace("-", "") or d1
            tot_pts, wwls, odx_c, odx_g, odx_km, lines = 0, set(), "", "", -1, []
            for idx, q in enumerate(qs, 1):
                ts = q.get("TS", "")
                ds, tm = ts[2:4]+ts[5:7]+ts[8:10], ts[11:13]+ts[14:16]
                mc = m_codes.get(str(q.get("Mode", "")).upper(), 0)
                digs = "".join(c for c in str(q.get("SentNr", "")).split()[0] if c.isdigit()) if str(q.get("SentNr", "")).strip() else ""
                snr = f"{int(digs):03d}" if digs else f"{idx:03d}"
                try: rnr = f"{int(q.get('NR', 0)):03d}"
                except: rnr = "000"
                tg = str(q.get("Exchange1", "") or "").upper()
                pts = int(q.get("Points", 0) or 0)
                tot_pts += pts
                w4 = large_square(tg)
                nw = "N" if (w4 and w4 not in wwls) else ""
                if nw: wwls.add(w4)
                if tg and my_grid:
                    km = int(round(distance(my_grid, tg)))
                    if km > odx_km: odx_km, odx_c, odx_g = km, q.get("Call", ""), tg
                lines.append(f"{ds};{tm};{q.get('Call','')};{mc};{q.get('SNT','')};{snr};{q.get('RCV','')};{rnr};;{tg};{pts};;{nw};;")
            fn = os.path.join(out_dir, f"{call_tag}_{ftag}.edi")
            with open(fn, "w", encoding="ascii", errors="ignore", newline="") as fh:
                w = lambda l: fh.write(l + "\r\n")
                w("[REG1TEST;1]"); w("TName=POLEVOY DEN"); w(f"TDate={d1};{d2}")
                w(f"PCall={parent.station.get('Call', '')}"); w(f"PWWLo={my_grid}"); w("PExch=")
                w(f"PAdr1={parent.station.get('Street1', '')}, {parent.station.get('Zip', '')} {parent.station.get('City', '')}, {parent.station.get('Country', '')}")
                w("PAdr2="); w(f"PSect={parent.contest_settings.get('OperatorCategory', '') if parent.contest_settings else ''}")
                w(f"PBand={pband}"); w(f"PClub={parent.station.get('Club', '').upper()}")
                w(f"RName={parent.station.get('Name', '')}"); w(f"RCall={parent.station.get('Call', '')}")
                w(f"RAdr1={parent.station.get('Street1', '')}"); w(f"RAdr2={parent.station.get('Street2', '')}")
                w(f"RPoCo={parent.station.get('Zip', '')}"); w(f"RCity={parent.station.get('City', '')}")
                w(f"RCoun={parent.station.get('Country', '')}"); w("RPhon="); w(f"RHBBS={parent.station.get('Email', '')}")
                w("MOpe1="); w("MOpe2="); w(f"STXEq={parent.station.get('STXeq', '')}")
                w(f"SPowe={parent.contest_settings.get('PowerCategory', '') if parent.contest_settings else ''}")
                w("SRXEq="); w(f"SAnte={parent.station.get('SAnte', '')}"); w(f"SAntH={parent.station.get('SAntH1', '')}")
                w(f"CQSOs={len(qs)};{mult}"); w(f"CQSOP={tot_pts}"); w(f"CWWLs={len(wwls)};0;1")
                w("CWWLB=0"); w("CExcs=0;0;1"); w("CExcB=0"); w("CDXCs=0;0;1"); w("CDXCB=0")
                w(f"CToSc={tot_pts}"); w(f"CODXC={odx_c};{odx_g};{odx_km}" if odx_km >= 0 else "CODXC=")
                w("[Remarks]"); w(f"[QSORecords;{len(qs)}]")
                for l in lines: w(l)
            saved.append(f"{os.path.basename(fn)} ({len(qs)} QSO, {tot_pts} pts)")
        parent.show_message_box("EDI logs saved:\n" + "\n".join(saved))

    def populate_history_info_line(self):
        """Show the call history entry for the callsign being typed."""
        parent = self.parent
        result = parent.database.fetch_call_history(parent.callsign.text())
        if result:
            parent.history_info.setText(
                f"{result.get('Call', '')}, {result.get('Name', '')}, "
                f"{result.get('Exch1', '')}, {result.get('UserText', '...')}"
            )
        else:
            parent.history_info.setText("")

    def check_call_history(self):
        """Prefill the sent locator from the call history file."""
        parent = self.parent
        result = parent.database.fetch_call_history(parent.callsign.text())
        if result:
            parent.history_info.setText(f"{result.get('UserText', '')}")
            if parent.fields.SntNrText.text() == "":
                parent.fields.SntNrText.setText(f"{result.get('Exch1', '')}")
