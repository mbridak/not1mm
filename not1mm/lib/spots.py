"""The spots store: schema, queries, and spot maintenance.

The cluster window feeds raw cluster spots in, the bandmap reads the table and
paints it.  The store is the single owner of the spots: it enriches a new spot
with the contest's dupe/multiplier answers, ages out old spots on its own
timer, and tells the view when the contents changed.
"""

from __future__ import annotations

import logging
import platform
import sqlite3
from datetime import UTC, datetime

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from not1mm.lib import contact_info
from not1mm.lib.ham_utility import band2banddef, khz2banddef
from not1mm.lib.preferences import Preferences

logger = logging.getLogger(__name__)

AGE_INTERVAL = 2000
CLEAR_FREQ = 0.1  # 100 Hz

# A cluster comment names the mode when the spot is not a phone spot; the
# rig's own mode is the fallback, so a dupe check by band+mode still works.
_SPOT_MODE_TOKENS = (
    ("FT8", "FT8"),
    ("FT4", "FT4"),
    ("RTTY", "RTTY"),
    ("CW", "CW"),
)


def spot_mode(spot: dict, radio_mode: str) -> str:
    """The mode to dupe-check a cluster spot against."""
    comment = spot.get("comment", "") or ""
    for token, mode in _SPOT_MODE_TOKENS:
        if token in comment:
            return mode
    return spot.get("mode", "") or radio_mode


def is_new_mult_spot(spot: dict) -> bool:
    """Whether a spot is a new multiplier in any of the three slots."""
    return any(spot.get(f"IsMultiplier{i}") for i in (1, 2, 3))


def spot_fields(info) -> dict:
    """The spots multiplier columns for a :class:`ContactInfo`.

    One ``Multiplier<N>``/``IsMultiplier<N>`` pair per multiplier the contest
    declares, in its own slot order, plus the dupe and invalid flags.  A
    multiplier with no value cannot be matched and cleared later, so it is
    never flagged as new; a slot the contest does not declare is left to the
    column default.
    """
    fields = {"IsDupe": int(info.is_dupe), "IsInvalid": int(info.is_invalid)}
    for slot, mult in enumerate(info.mults, start=1):
        value = "" if mult.value is None else str(mult.value)
        fields[f"Multiplier{slot}"] = value
        fields[f"IsMultiplier{slot}"] = int(bool(value) and mult.is_new)
    return fields


class Spots(QObject):
    """The in-memory spots table and everything that maintains it."""

    changed = pyqtSignal()

    def __init__(self, main_window=None, parent=None):
        super().__init__(parent)
        self.main_window = main_window
        self.settings = Preferences.data()
        self.agetime = int(self.settings.get("cluster_expire", 1))
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = self.row_factory
        self.cursor = self.db.cursor()
        sql_command = (
            "create table spots ("
            "callsign VARCHAR(15) NOT NULL, "
            "ts DATETIME NOT NULL, "
            "freq DOUBLE NOT NULL, "  # in kHz
            "band DOUBLE, "  # in MHz, the canonical DXLOG.Band value
            "mode VARCHAR(6), "
            "spotter VARCHAR(15) NOT NULL, "
            "comment VARCHAR(45), "
            "Multiplier1 VARCHAR(15), "
            "Multiplier2 VARCHAR(15), "
            "Multiplier3 VARCHAR(15), "
            "IsMultiplier1 BOOLEAN DEFAULT 0, "
            "IsMultiplier2 BOOLEAN DEFAULT 0, "
            "IsMultiplier3 BOOLEAN DEFAULT 0, "
            "IsDupe BOOLEAN DEFAULT 0, "
            "IsInvalid BOOLEAN DEFAULT 0);"
        )
        self.cursor.execute(sql_command)

        self.cursor.execute("CREATE INDEX spot_call_index ON spots (callsign);")
        self.cursor.execute("CREATE INDEX spot_freq_index ON spots (freq);")
        self.cursor.execute("CREATE INDEX spot_ts_index ON spots (ts);")
        self.cursor.execute(
            "CREATE INDEX spot_call_freq_idx ON spots (callsign, freq);"
        )
        self.cursor.execute("CREATE INDEX spot_ts_marked_idx ON spots (ts, comment);")

        self.db.commit()

        self.age_timer = QTimer(self)
        self.age_timer.setInterval(AGE_INTERVAL)
        self.age_timer.timeout.connect(self.age)

    def start_aging(self) -> None:
        """Start the timer that deletes spots older than ``agetime``."""
        self.age_timer.start()

    def set_agetime(self, minutes: int) -> None:
        """Set how many minutes a spot stays; 0 disables aging."""
        self.agetime = int(minutes)

    def age(self) -> None:
        """Delete expired spots, telling the view only if a row went."""
        if self.agetime:
            self.delete_spots(self.agetime)

    def ingest(self, spot: dict) -> None:
        """Take a raw cluster spot: enrich it, store it, notify the view.

        The cluster window passes the fields it parsed from a ``DX de`` line;
        the spot still carries ``dx`` rather than ``callsign``.  Enrichment is
        skipped when there is no contest to answer for the call.
        """
        spot = dict(spot)
        spot["callsign"] = spot.get("dx") or spot.get("callsign", "")
        self.enrich(spot)
        self.addspot(
            spot,
            clear_freq=self.settings.get("bandmap_spots_clear_freq", False),
        )

    def enrich(self, spot: dict) -> None:
        """Tag *spot* with its contact_info answers.

        The bandmap colours a spot that is a new multiplier; the contest's
        ``contact_info()`` answers that from the call alone.  The band and mode
        used for the lookup come from the spot's frequency and comment.
        """
        main = self.main_window
        if main is None or getattr(main, "contest", None) is None:
            return
        band = khz2banddef(spot.get("freq", 0), unknown_band=True).band_mhz
        radio_state = getattr(main, "radio_state", {})
        mode = spot_mode(spot, radio_state.get("mode", ""))
        call = spot.get("dx") or spot.get("callsign", "")
        info = contact_info.build(main, main.contest, call, band=band, mode=mode)
        spot.update(spot_fields(info))

    def mark(self, callsign: str, freq: float, comment: str) -> None:
        """Add a spot that should not age out (a CQ or the last contact)."""
        the_utc_time = datetime.now(UTC).isoformat(" ")[:19].split()[1]
        self.addspot(
            {
                "ts": "2099-01-01 " + the_utc_time,
                "callsign": callsign,
                "freq": freq,
                "mode": "DX",
                "comment": comment,
            },
            clear_freq=True,
        )

    def contact_logged(self, contest, contact: dict) -> None:
        """Un-green spots the just-logged contact has made worked.

        Uses the logged contact, not the last lookup, so an exchange-derived
        multiplier is the value that was actually written to the log.
        """
        if contest is None:
            return
        values = [mult.value for mult in contest.contact_mults(contact)]
        self.clear_multipliers(contact.get("Band", 0.0), values)

    @staticmethod
    def row_factory(cursor, row):
        """
        cursor.description:
        (name, type_code, display_size,
        internal_size, precision, scale, null_ok)
        row: (value, value, ...)
        """
        return {
            col[0]: row[idx]
            for idx, col in enumerate(
                cursor.description,
            )
        }

    def get_like_calls(self, call: str) -> dict:
        """
        Returns spots where the spotted callsigns contain the supplied string.

        Parameters
        ----------
        call : str
        The callsign to search for.

        Returns
        -------
        a dict like:

        {'K5TUX': [14.0, 21.0], 'N2CQR': [14.0], 'NE4RD': [14.0]}
        """
        try:
            self.cursor.execute(
                f"select distinct callsign from spots where callsign like '%{call}%' ORDER by callsign ASC;"
            )
            result = self.cursor.fetchall()
            return result
        except sqlite3.OperationalError as exception:
            logger.debug("%s", exception)
            return {}

    def addspot(self, spot: dict, clear_freq=False) -> None:
        """
        Add spot to database, replacing any previous spots with the same call
        on the same band.

        Parameters
        ----------
        spot: Dict
        A dict of the form: {'ts': datetime, 'callsign': str, 'freq': float,
        'band': str,'mode': str,'spotter': str, 'comment': str}

        clear_freq: bool
        If True, delete any previous spots around this frequency.

        Returns
        -------
        Nothing.
        """

        if "band" in spot:
            band = band2banddef(spot.get("band", ""), unknown_band=True)
        else:
            band = khz2banddef(spot.get("freq"), unknown_band=True)

        try:
            delete_call_q = (
                "delete from spots where callsign = ? and freq between ? and ?"
            )
            if "MARKED" not in spot.get("comment", ""):
                # new spot is not MARKED, don't overwrite any MARKED spot
                delete_call_q += " and comment not like '%MARKED%'"
            self.cursor.execute(
                delete_call_q, (spot.get("callsign"), band.start, band.end)
            )

            if clear_freq:
                clear_freq_q = "delete from spots where freq between ? and ?"
                if "MARKED" not in spot.get("comment", ""):
                    clear_freq_q += " and comment not like '%MARKED%'"
                clear_freq_q += ";"
                self.cursor.execute(
                    clear_freq_q,
                    (spot.get("freq") - CLEAR_FREQ, spot.get("freq") + CLEAR_FREQ),
                )

            self.cursor.execute(
                "INSERT INTO spots(callsign, ts, freq, band, mode, spotter, "
                "comment, Multiplier1, Multiplier2, Multiplier3, "
                "IsMultiplier1, IsMultiplier2, IsMultiplier3, IsDupe, IsInvalid) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    spot["callsign"],
                    spot.get("ts", datetime.now(UTC).isoformat(" ")[:19]),
                    spot["freq"],
                    band.band_mhz,
                    spot.get("mode", None),
                    spot.get("spotter", platform.node()),
                    spot.get("comment", ""),
                    str(spot.get("Multiplier1", "") or ""),
                    str(spot.get("Multiplier2", "") or ""),
                    str(spot.get("Multiplier3", "") or ""),
                    int(bool(spot.get("IsMultiplier1", False))),
                    int(bool(spot.get("IsMultiplier2", False))),
                    int(bool(spot.get("IsMultiplier3", False))),
                    int(bool(spot.get("IsDupe", False))),
                    int(bool(spot.get("IsInvalid", False))),
                ),
            )
            inserted = self.cursor.rowcount > 0
            self.db.commit()
        except sqlite3.IntegrityError:
            inserted = False
        if inserted:
            self.changed.emit()

    def clear_multipliers(self, band: float, values) -> bool:
        """Clear the new-mult flag on spots that match a just-logged contact.

        For each of the three multiplier slots, a spot carrying the same value
        on the same band is no longer a new multiplier.  Returns whether any
        row changed, so the caller can skip a redraw.
        """
        changed = False
        for slot, value in enumerate(list(values)[:3], start=1):
            if value in (None, ""):
                continue
            self.cursor.execute(
                f"update spots set IsMultiplier{slot} = 0 "
                f"where Multiplier{slot} = ? and band = ?",
                (str(value), float(band)),
            )
            changed = changed or self.cursor.rowcount > 0
        self.db.commit()
        if changed:
            self.changed.emit()
        return changed

    def markspot(self, spot: dict, clear_freq=False) -> None:
        """
        Marks a spot that was rightclicked.
        Changes the time to the future so the marked spot does not get
        removed with the other normal spots.
        """
        the_UTC_time = datetime.now(UTC).isoformat(" ")[:19].split()[1]
        ts = "2099-01-01 " + the_UTC_time
        try:
            self.cursor.execute(
                f"update spots set ts='{ts}', comment='{spot.get('comment', '')}' where freq='{spot.get('freq', '')}' and callsign='{spot.get('callsign', '')}';"
            )
            changed = self.cursor.rowcount > 0
            self.db.commit()
        except sqlite3.IntegrityError:
            changed = False
        if changed:
            self.changed.emit()

    def getspots(self) -> list:
        """
        Return a list of spots, sorted by the ascending frequency of the spot.

        Parameters
        ----------
        None

        Returns
        -------
        a list of dicts.
        """
        try:
            self.cursor.execute("select * from spots order by freq ASC;")
            return self.cursor.fetchall()
        except sqlite3.OperationalError:
            return ()

    def getspotsinband(self, start: float, end: float) -> list:
        """
        Returns spots in a list of dicts where the spotted frequency
        is in the range defined, in ascending order.

        Parameters
        ----------
        start : float
        The start frequency.
        end : float
        The end frequency.

        Returns
        -------
        A list of dicts.
        """
        self.cursor.execute(
            "select * from spots where freq >= ? and freq <= ? order by freq ASC;",
            (start, end),
        )
        return self.cursor.fetchall()

    def get_next_spot(self, current: float, limit: float) -> dict:
        """
        Return a list of dict where freq range is defined by current and limit.
        The list is sorted by the ascending frequency of the spot.

        Parameters
        ----------
        current : float
        The current frequency.
        limit : float
        The limit frequency.

        Returns
        -------
        A dict of the spot.
        """
        self.cursor.execute(
            "select * from spots where freq > ? and freq <= ? order by freq ASC;",
            (current, limit),
        )
        return self.cursor.fetchone()

    def get_matching_spot(self, dx: str, start: float, end: float) -> dict:
        """
        Return the first spot matching supplied dx partial callsign.

        Parameters
        ----------
        dx : str
        The dx partial callsign.
        start : float
        The start frequency.
        end : float
        The end frequency.

        Returns
        -------
        A dict of the spot.
        """

        self.cursor.execute(
            "select * from spots where freq >= ? and freq <= ? and callsign like ?;",
            (start, end, f"%{dx}%"),
        )
        return self.cursor.fetchone()

    def get_prev_spot(self, current: float, limit: float) -> dict:
        """
        Return a list of dict where freq range is defined in descending order.

        Parameters
        ----------
        current : float
        The current frequency.
        limit : float
        The limit frequency.

        Returns
        -------
        A list of dicts.
        """
        self.cursor.execute(
            "select * from spots where freq < ? and freq >= ? order by freq DESC;",
            (current, limit),
        )
        return self.cursor.fetchone()

    def delete_spot(self, call: str, freq: float) -> None:
        """
        Delete a spot identified by call and frequency.
        """
        self.cursor.execute(
            "delete from spots where callsign = ? and freq = ?", (call, freq)
        )
        changed = self.cursor.rowcount > 0
        self.db.commit()
        if changed:
            self.changed.emit()

    def delete_spots(self, minutes: int) -> None:
        """
        Delete spots older than the specified number of minutes.

        Parameters
        ----------
        minutes : int
        The number of minutes to delete.

        Returns
        -------
        None
        """
        self.cursor.execute(
            "delete from spots where ts < datetime('now', ?) and comment not like '%MARKED%';",
            (f"-{minutes} minutes",),
        )
        changed = self.cursor.rowcount > 0
        self.db.commit()
        if changed:
            self.changed.emit()

    def delete_marks(self) -> None:
        """Delete marked spots."""
        self.cursor.execute("delete from spots where ts > datetime('now');")
        changed = self.cursor.rowcount > 0
        self.db.commit()
        if changed:
            self.changed.emit()
