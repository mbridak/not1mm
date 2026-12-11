"""SRR Field Day on VHF (Полевой день на УКВ)

Rules: https://srr.ru/wp-content/uploads/2026/06/Reglament_CHR_PD_UKV_2026.pdf
Contest calendar: https://contest.srr.ru/vhf
REG1TEST EDI sample (another SRR-family contest, used as a format reference):
https://hamradiors.org/wp-content/uploads/2026/08/VHF-CUP-SRRS-2026-rules-eng.pdf

145 MHz and above, once per band, CW and phone (SSB/FM).  The exchange is
RS(T), a serial starting at 001 on each band, and the 6-character locator.
A contact scores one point per kilometre, scaled by the band factor: 145 MHz
1, 435 MHz 2, 1.3 GHz 4, 5.7 GHz and above 6.  The log is EDI, one file per
band.

Only the parts that differ from :mod:`not1mm.lib.contest` are here.
"""

import os
from collections import defaultdict
from decimal import Decimal

from PyQt6 import QtWidgets

from not1mm.lib.contest import ContestBase
from not1mm.lib.fields import DEFAULT_ENTRY_WINDOW
from not1mm.lib.ham_utility import distance, khz2banddef
from not1mm.lib.modes import normalize_mode

# Points per kilometre, by band name (rules 9).  The 2026 rules list 145 MHz,
# 435 MHz, 1.3 GHz, 5.7 GHz, 10 GHz and 24 GHz; 5.7 GHz and above all score 6.
BAND_MULT = {
    "2m": 1,
    "70cm": 2,
    "23cm": 4,
    "6cm": 6,
    "3cm": 6,
    "1.25cm": 6,
}


def band_name(band) -> str:
    """The band name for a band name or a canonical MHz value."""
    text = str(band or "")
    if text in BAND_MULT:
        return text
    try:
        found = khz2banddef(Decimal(text) * 1000)
    except (ArithmeticError, ValueError):
        return ""
    return found.name if found else ""


def get_band_mult(band) -> int:
    """The points per kilometre for *band*, by name or by MHz value."""
    return BAND_MULT.get(band_name(band), 1)


def large_square(grid):
    """Return the 4-character large square (e.g. JO49) from a 6-character locator."""
    if not grid or len(grid) < 4:
        return ""
    return grid[:4].upper()


class Contest(ContestBase):
    """SRR Field Day on VHF (Полевой день)."""

    DisplayName = "FD-SRR"
    CabrilloName = "FD-SRR"
    # The contest is mixed CW and phone (SSB/FM); "BOTH" also shows the
    # CW-speed control, which "ALL" did not.
    Mode = "BOTH"
    EXCHANGE_HINT = "# + 6char grid"
    # Rule 9: a station is worked once per band.
    DupeType = 2
    WritesEDI = True
    EdiName = "POLEVOY DEN"
    # Rule 6: 145 MHz, 435 MHz, 1.3 GHz, 5.7 GHz, 10 GHz and 24 GHz.
    Bands = (144, 432, 1296, 5650, 10000, 24000)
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
                bd = khz2banddef(
                    Decimal(str(parent.radio_state["vfoa"])) / Decimal("1000")
                )
                band = bd.name if bd else ""
            sql = (
                "select count(*) + 1 as serial_nr from DXLOG where ContestNR = ? and Band = ?;"
                if band
                else "select count(*) + 1 as serial_nr from DXLOG where ContestNR = ?;"
            )
            args = (
                (parent.database.current_contest, band)
                if band
                else (parent.database.current_contest,)
            )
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

    def cabrillo_mode(self, mode: str) -> str:
        """FM is its own mode in this VHF contest."""
        if normalize_mode(mode) == "FM":
            return "FM"
        return super().cabrillo_mode(mode)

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
        out_dir = QtWidgets.QFileDialog.getExistingDirectory(
            parent, "Select output folder for EDI files", os.path.expanduser("~")
        )
        if not out_dir:
            return
        b_names = {
            "2m": "144 MHz",
            "70cm": "432 MHz",
            "23cm": "1,3 GHz",
            "6cm": "5,7 GHz",
            "3cm": "10 GHz",
            "1.25cm": "24 GHz",
        }
        f_tags = {
            "2m": "144MHz",
            "70cm": "432MHz",
            "23cm": "1.3GHz",
            "6cm": "5.7GHz",
            "3cm": "10GHz",
            "1.25cm": "24GHz",
        }
        m_codes = {
            "SSB": 1,
            "CW": 2,
            "AM": 5,
            "FM": 6,
            "RTTY": 7,
        }
        by_band = defaultdict(list)
        for q in all_qso:
            fv = q.get("Freq", 0)
            bd = khz2banddef(Decimal(str(fv))) if fv else None
            by_band[bd.name if bd else str(q.get("Band", "unknown"))].append(q)
        call_tag = parent.station.get("Call", "").upper().replace("/", "-")
        my_grid = str(parent.station.get("GridSquare", "") or "").upper()
        saved = []
        for band, qs in by_band.items():
            pband, ftag = b_names.get(band, band), f_tags.get(band, band)
            d1 = qs[0].get("TS", "")[:10].replace("-", "")
            d2 = qs[-1].get("TS", "")[:10].replace("-", "") or d1
            tot_pts, wwls, odx_c, odx_g, odx_km, lines = 0, set(), "", "", -1, []
            for idx, q in enumerate(qs, 1):
                ts = q.get("TS", "")
                ds, tm = ts[2:4] + ts[5:7] + ts[8:10], ts[11:13] + ts[14:16]
                mc = m_codes.get(str(q.get("Mode", "")).upper(), 0)
                digs = (
                    "".join(
                        c for c in str(q.get("SentNr", "")).split()[0] if c.isdigit()
                    )
                    if str(q.get("SentNr", "")).strip()
                    else ""
                )
                snr = f"{int(digs):03d}" if digs else f"{idx:03d}"
                try:
                    rnr = f"{int(q.get('NR', 0)):03d}"
                except:
                    rnr = "000"
                tg = str(q.get("Exchange1", "") or "").upper()
                pts = int(q.get("Points", 0) or 0)
                tot_pts += pts
                w4 = large_square(tg)
                nw = "N" if (w4 and w4 not in wwls) else ""
                if nw:
                    wwls.add(w4)
                if tg and my_grid:
                    km = int(round(distance(my_grid, tg)))
                    if km > odx_km:
                        odx_km, odx_c, odx_g = km, q.get("Call", ""), tg
                lines.append(
                    f"{ds};{tm};{q.get('Call','')};{mc};{q.get('SNT','')};{snr};{q.get('RCV','')};{rnr};;{tg};{pts};;{nw};;"
                )
            fn = os.path.join(out_dir, f"{call_tag}_{ftag}.edi")
            with open(fn, "w", encoding="ascii", errors="ignore", newline="") as fh:
                w = lambda l: fh.write(l + "\r\n")
                w("[REG1TEST;1]")
                w(f"TName={self.EdiName}")
                w(f"TDate={d1};{d2}")
                w(f"PCall={parent.station.get('Call', '')}")
                w(f"PWWLo={my_grid}")
                w("PExch=")
                w(
                    f"PAdr1={parent.station.get('Street1', '')}, {parent.station.get('Zip', '')} {parent.station.get('City', '')}, {parent.station.get('Country', '')}"
                )
                w("PAdr2=")
                w(
                    f"PSect={parent.contest_settings.get('OperatorCategory', '') if parent.contest_settings else ''}"
                )
                w(f"PBand={pband}")
                w(f"PClub={parent.station.get('Club', '').upper()}")
                w(f"RName={parent.station.get('Name', '')}")
                w(f"RCall={parent.station.get('Call', '')}")
                w(f"RAdr1={parent.station.get('Street1', '')}")
                w(f"RAdr2={parent.station.get('Street2', '')}")
                w(f"RPoCo={parent.station.get('Zip', '')}")
                w(f"RCity={parent.station.get('City', '')}")
                w(f"RCoun={parent.station.get('Country', '')}")
                w("RPhon=")
                w(f"RHBBS={parent.station.get('Email', '')}")
                w("MOpe1=")
                w("MOpe2=")
                w(f"STXEq={parent.station.get('STXeq', '')}")
                w(
                    f"SPowe={parent.contest_settings.get('PowerCategory', '') if parent.contest_settings else ''}"
                )
                w("SRXEq=")
                w(f"SAnte={parent.station.get('SAnte', '')}")
                w(f"SAntH={parent.station.get('SAntH1', '')}")
                w(f"CQSOs={len(qs)};1")
                w(f"CQSOP={tot_pts}")
                w(f"CWWLs={len(wwls)};0;1")
                w("CWWLB=0")
                w("CExcs=0;0;1")
                w("CExcB=0")
                w("CDXCs=0;0;1")
                w("CDXCB=0")
                w(f"CToSc={tot_pts}")
                w(f"CODXC={odx_c};{odx_g};{odx_km}" if odx_km >= 0 else "CODXC=")
                w("[Remarks]")
                w(f"[QSORecords;{len(qs)}]")
                for l in lines:
                    w(l)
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
