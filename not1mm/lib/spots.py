"""The spots store: schema, queries, and spot maintenance.

The cluster window feeds raw cluster spots in, the bandmap reads the table and
paints it.  The store is the single owner of the spots: it enriches a new spot
with the contest's dupe/multiplier answers, ages out old spots on its own
timer, and tells the view when the contents changed.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import UTC, datetime
from urllib.parse import quote, unquote

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QTextBlockUserData

from not1mm.lib import contact_info
from not1mm.lib.ham_utility import band2banddef, khz2banddef, mode_from_freq
from not1mm.lib.modes import logged_mode_clears, normalize_mode
from not1mm.lib.preferences import Preferences

logger = logging.getLogger(__name__)

AGE_RUN_INTERVAL = 60_000  # housekeeping runs once a minute
AGE_RUN_GRACE = 250  # land just after the clock minute, not on it
CLEAR_FREQ = 0.1  # 100 Hz

SPOTS_LEVEL = {
    4: "Show only marked",
    3: "Show new mults",
    2: "Show new QSOs",
    1: "Include dupes",  # excludes invalid
    0: "Show all spots",
}

SPOT_SORT_ORDER = {
    "frequency": "freq ASC, callsign ASC",
    "age": "ts DESC, rowid DESC",
    "points": (
        "IsMultiplier1 + IsMultiplier2 + IsMultiplier3 DESC, "
        "Points DESC, freq ASC, callsign ASC"
    ),
    "bearing": "bearing IS NULL, bearing ASC, freq ASC, callsign ASC",
}


def _level_predicate(level: int) -> str:
    if level == 4:
        return "false"
    if level == 3:
        return "IsMultiplier1 = 1 or IsMultiplier2 = 1 or IsMultiplier3 = 1"
    if level == 2:
        return "IsDupe = 0 and IsInvalid = 0"
    if level == 1:
        return "IsInvalid = 0"
    return "true"


def spot_matches_level(spot: dict | None, level: int) -> bool:
    """Whether a spot is shown at the given visibility *level*."""
    if spot is None:
        return True
    try:
        level = int(level)
    except (TypeError, ValueError):
        level = 0

    if level == 4:
        return bool(spot.get("IsMarked"))
    if level == 3:
        return bool(
            spot.get("IsMultiplier1")
            or spot.get("IsMultiplier2")
            or spot.get("IsMultiplier3")
        )
    if level == 2:
        return not spot.get("IsDupe") and not spot.get("IsInvalid")
    if level == 1:
        return not spot.get("IsInvalid")
    return True


def spot_href(spot: dict) -> str:
    """Build the anchor href that identifies *spot*."""
    call = spot.get("callsign") or ""
    return f"spot:{spot.get('freq')}:{quote(call, safe='')}"


def parse_spot_href(href: str) -> dict | None:
    """Turn a spot href back into a TUNE command, or None."""
    parts = href.split(":", 2)
    if len(parts) != 3 or parts[0] != "spot":
        return None
    try:
        freq = float(parts[1])
    except ValueError:
        return None
    call = unquote(parts[2])
    if not call:
        return None
    return {"cmd": "TUNE", "freq": freq, "spot": call}


def millis_until_next_minute(now=None) -> int:
    """Milliseconds from *now* to just after the next clock minute.

    The spots timer is aligned to the wall clock so a timed dupe period and
    spot aging change on the minute, whenever the application was started.
    """
    now = now or datetime.now(UTC)
    elapsed = now.second * 1000 + now.microsecond // 1000
    return AGE_RUN_INTERVAL - elapsed + AGE_RUN_GRACE


# Spot comment tokens that can sensibly appear in cluster spots that name the
# mode.  The token is raw; the stored value is its internal normalized form.
_SPOT_MODE_TOKENS = (
    "CW",
    "USB",
    "LSB",
    "SSB",
    "AM",
    "FM",
    "FT8",
    "FT4",
    "PSK31",
    "PSK63",
    "PSK",
    "RTT",  # RBN spots report "RTT 25dB Q:9+ Z:14"
)


def spot_mode(spot: dict, radio_mode: str, freq_khz=None) -> str:
    """The internal mode of a cluster spot.

    The comment wins, then the band's CW/SSB edges, then the rig's mode.
    """
    comment = (spot.get("comment", "") or "").upper()
    for token in _SPOT_MODE_TOKENS:
        if token in comment:
            return normalize_mode(token)
    if freq_khz is None:
        freq_khz = spot.get("freq")
    if freq_khz is not None:
        derived = mode_from_freq(freq_khz)
        if derived:
            return normalize_mode(derived)
    return normalize_mode(spot.get("mode", "")) or normalize_mode(radio_mode)


def spot_fields(info) -> dict:
    """The spots columns derived from a :class:`ContactInfo`.

    One ``Multiplier<N>``/``IsMultiplier<N>`` pair per multiplier the contest
    declares, in its own slot order, plus the points, dupe and invalid flags
    and the bearing.  A multiplier with no value cannot be matched and cleared
    later, so it is never flagged as new; a slot the contest does not declare
    is left to the column default.
    """
    fields = {
        "IsDupe": int(info.is_dupe),
        "IsInvalid": int(info.is_invalid),
        "Points": int(info.points),
        "bearing": None if info.beam is None else int(info.beam),
    }
    for slot, mult in enumerate(info.mults, start=1):
        value = "" if mult.value is None else str(mult.value)
        fields[f"Multiplier{slot}"] = value
        fields[f"IsMultiplier{slot}"] = int(bool(value) and mult.is_new)
    return fields


class SpotLineData(QTextBlockUserData):
    """Spot data attached to a rendered line in the cluster or spot list."""

    def __init__(self, spot: dict):
        super().__init__()
        self.spot = dict(spot)


class Spots(QObject):
    """The in-memory spots table and everything that maintains it."""

    changed = pyqtSignal()

    def __init__(self, main_window=None, parent=None):
        super().__init__(parent)
        self.main_window = main_window
        self.settings = Preferences.data()
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = self.row_factory
        self.cursor = self.db.cursor()
        sql_command = (
            "create table spots ("
            "callsign VARCHAR(15) NOT NULL, "
            "ts DATETIME NOT NULL, "
            "freq DOUBLE NOT NULL, "  # in kHz
            "band DOUBLE NOT NULL, "  # in MHz, the canonical DXLOG.Band value
            "mode VARCHAR(6), "
            "spotter VARCHAR(15) NOT NULL, "
            "comment VARCHAR(45), "
            "bearing INTEGER, "
            "Points INTEGER DEFAULT 0, "
            "Multiplier1 VARCHAR(15), "
            "Multiplier2 VARCHAR(15), "
            "Multiplier3 VARCHAR(15), "
            "IsMultiplier1 BOOLEAN DEFAULT 0, "
            "IsMultiplier2 BOOLEAN DEFAULT 0, "
            "IsMultiplier3 BOOLEAN DEFAULT 0, "
            "IsDupe BOOLEAN DEFAULT 0, "
            "IsInvalid BOOLEAN DEFAULT 0, "
            "IsMarked BOOLEAN DEFAULT 0);"
        )
        self.cursor.execute(sql_command)

        self.cursor.execute("CREATE INDEX spot_call_index ON spots (callsign);")
        self.cursor.execute("CREATE INDEX spot_freq_index ON spots (freq);")
        self.cursor.execute("CREATE INDEX spot_ts_index ON spots (ts);")
        self.cursor.execute(
            "CREATE INDEX spot_call_freq_idx ON spots (callsign, freq);"
        )
        self.cursor.execute("CREATE INDEX spot_ts_marked_idx ON spots (ts, IsMarked);")

        self.db.commit()

        self.age_timer = QTimer(self)
        self.age_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.age_timer.setInterval(AGE_RUN_INTERVAL)
        self.age_timer.timeout.connect(self.tick)

    def start_aging(self) -> None:
        """Start the housekeeping at the next clock minute."""
        self.age_timer.setInterval(millis_until_next_minute())
        self.age_timer.start()

    def tick(self) -> None:
        """Run the once-a-minute housekeeping and line up with the clock."""
        logger.debug("Running spots housekeeping")
        self.age()
        main = self.main_window
        contest = getattr(main, "contest", None) if main is not None else None
        needs_refresh = getattr(contest, "needs_refresh", None)
        if needs_refresh is not None and needs_refresh():
            logger.debug(
                "Contest period changed (or first run), triggering spots refresh"
            )
            self.refresh()
        self.age_timer.setInterval(millis_until_next_minute())

    def age(self) -> None:
        """Delete expired spots, telling the view only if a row went."""
        minutes = int(self.settings.get("cluster_expire", 10))
        if minutes:
            self.delete_spots(minutes)

    def _radio_mode(self) -> str:
        """The rig's current raw mode, when there is a main window."""
        main = self.main_window
        if main is None:
            return ""
        return getattr(main, "radio_state", {}).get("mode", "")

    def ingest(self, spot: dict) -> dict:
        """Take a raw cluster spot: enrich it, store it, notify the view.

        The cluster window passes the fields it parsed from a ``DX de`` line.
        Enrichment is skipped when there is no contest to answer for the call.
        Beacons are never valid contacts. Returns the enriched spot so the
        caller can tell how it was scored.
        """
        spot = dict(spot)
        self.enrich(spot)
        if spot.get("callsign", "").endswith("/B") or spot.get(
            "comment", ""
        ).startswith(("BCN", "DXF")):
            spot["IsInvalid"] = 1
            spot["IsMultiplier1"] = 0
            spot["IsMultiplier2"] = 0
            spot["IsMultiplier3"] = 0
        self.addspot(
            spot,
            clear_freq=self.settings.get("bandmap_spots_clear_freq", False),
        )
        return spot

    def enrich(self, spot: dict) -> None:
        """Tag *spot* with its contact_info answers.

        The spot stores the same internal mode as DXLOG.Mode; enrichment is
        skipped without a contest, but the mode is still filled in.
        """
        mode = spot_mode(spot, self._radio_mode(), spot.get("freq"))
        spot["mode"] = mode
        now = datetime.now(UTC).isoformat(" ")[:19]
        if not spot.get("ts"):
            spot["ts"] = now

        main = self.main_window
        contest = getattr(main, "contest", None) if main is not None else None
        if main is None or contest is None:
            spot["bearing"] = None
            return

        band = khz2banddef(spot.get("freq", 0), unknown_band=True).band_mhz
        call = spot.get("callsign", "")
        context = {"Call": call, "TS": now}
        info = contact_info.build(
            main, contest, call, band=band, mode=mode, context=context
        )
        spot.update(spot_fields(info))

    def refresh(self, now=None) -> None:
        """Re-evaluate every stored spot against the current contest and log.

        Spots are enriched when they arrive, so a contest change or a log
        import/edit/delete can leave their multiplier and dupe flags stale.
        Recompute them in place, updating only the values that changed.  The
        bandmap asks whether a spot is a dupe *now*, so the dupe rule uses one
        current timestamp for the whole pass.
        """
        logger.debug("Running spots refresh")

        main = self.main_window
        contest = getattr(main, "contest", None) if main is not None else None
        if main is None or contest is None:
            return
        stamp = (now or datetime.now(UTC)).strftime("%Y-%m-%d %H:%M:%S")
        self.cursor.execute("select rowid, * from spots")
        rows = self.cursor.fetchall()
        if not rows:
            return

        cache = {}
        changed = False
        for row in rows:
            callsign = row.get("callsign", "")
            if not callsign:
                continue
            band = row.get("band")
            if band is None:
                band = khz2banddef(row.get("freq", 0), unknown_band=True).band_mhz
            mode = row.get("mode") or ""
            key = (callsign, band, mode)
            fields = cache.get(key)
            if fields is None:
                context = {"Call": callsign, "TS": stamp}
                info = contact_info.build(
                    main,
                    contest,
                    callsign,
                    band=band,
                    mode=mode,
                    context=context,
                )
                # Start blank so a contest with fewer multipliers does not
                # leave the previous contest's values behind.
                fields = {
                    "Multiplier1": "",
                    "Multiplier2": "",
                    "Multiplier3": "",
                    "IsMultiplier1": 0,
                    "IsMultiplier2": 0,
                    "IsMultiplier3": 0,
                }
                fields.update(spot_fields(info))
                cache[key] = fields

            updates = []
            params = []
            for column, value in fields.items():
                if row.get(column) != value:
                    updates.append(f"{column} = ?")
                    params.append(value)
            if updates:
                params.append(row["rowid"])
                self.cursor.execute(
                    f"update spots set {', '.join(updates)} where rowid = ?",
                    tuple(params),
                )
                changed = True

        self.db.commit()
        if changed:
            logger.debug("Notifying bandmap about changes")
            self.changed.emit()

    def mark(
        self,
        callsign: str,
        freq: float,
        comment: str,
        marked: bool = False,
        replace: bool = False,
    ) -> None:
        """Add a synthetic spot at the VFO (a CQ or the current call).

        Marked spots use the normal timestamp; the flag, not a future
        timestamp, keeps them alive.  With *replace*, other spots for the
        callsign on the band are dropped first so the CQ marker moves with
        the VFO instead of piling up.  Otherwise an identical callsign and
        frequency is replaced, so pressing Mark twice does not duplicate it.

        The spot carries the same scoring columns as a cluster spot, so the
        bandmap paints a call added here green when it is a new multiplier.
        """
        band = khz2banddef(freq, unknown_band=True)
        if replace:
            self.cursor.execute(
                "delete from spots where callsign = ? and freq between ? and ?",
                (callsign, band.start, band.end),
            )
        else:
            delete_q = "delete from spots where callsign = ? and freq = ?"
            if not marked:
                # Never touch an existing marked spot.
                delete_q += " and IsMarked = 0"
            self.cursor.execute(delete_q, (callsign, freq))
        self.db.commit()

        mode = normalize_mode(self._radio_mode()) or "DIGI"
        now = datetime.now(UTC).isoformat(" ")[:19]
        spot = {
            "callsign": callsign,
            "freq": freq,
            "mode": mode,
            "comment": comment,
            "IsMarked": marked,
            "ts": now,
            "bearing": None,
        }
        main = self.main_window
        contest = getattr(main, "contest", None) if main is not None else None
        if callsign != "CQ" and main is not None and contest is not None:
            context = {
                "Call": callsign,
                "Band": band.band_mhz,
                "Mode": mode,
                "TS": now,
            }
            info = contact_info.build(
                main,
                contest,
                callsign,
                band=band.band_mhz,
                mode=mode,
                context=context,
            )
            spot.update(spot_fields(info))
        self.addspot(spot, clear_freq=True)

    def contact_logged(self, contest, contact: dict) -> None:
        """Un-green the spots the just-logged contact has made worked.

        Uses the logged contact, not the last lookup, so an exchange-derived
        multiplier is the value that was actually written to the log.  A mark
        for the call on the logged band goes away too, and the call's spots
        are re-scored because it may have become a dupe.
        """
        self.clear_marks(contact.get("Call", ""), contact.get("Band", 0.0))
        if contest is None:
            return
        self.clear_multipliers(contact, contest.contact_mults(contact))
        self.refresh_dupes(contest, contact)

    def clear_marks(self, callsign: str, band: float) -> None:
        """Remove the marks for a call on one band (it was just worked)."""
        self.cursor.execute(
            "delete from spots where IsMarked = 1 and callsign = ? and band = ?",
            (callsign, float(band or 0.0)),
        )
        changed = self.cursor.rowcount > 0
        self.db.commit()
        if changed:
            self.changed.emit()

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
                "delete from spots where callsign = ? and freq between ? and ? "
                "and IsMarked = 0"
            )
            self.cursor.execute(
                delete_call_q, (spot.get("callsign"), band.start, band.end)
            )

            if clear_freq:
                self.cursor.execute(
                    "delete from spots where freq between ? and ? and IsMarked = 0",
                    (spot.get("freq") - CLEAR_FREQ, spot.get("freq") + CLEAR_FREQ),
                )

            self.cursor.execute(
                "INSERT INTO spots(callsign, ts, freq, band, mode, spotter, "
                "comment, bearing, Points, Multiplier1, Multiplier2, Multiplier3, "
                "IsMultiplier1, IsMultiplier2, IsMultiplier3, IsDupe, IsInvalid, "
                "IsMarked) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    spot["callsign"],
                    spot.get("ts", datetime.now(UTC).isoformat(" ")[:19]),
                    spot["freq"],
                    band.band_mhz,
                    spot.get("mode", None),
                    spot.get("spotter", self.settings.get("current_op", "")),
                    spot.get("comment", ""),
                    spot.get("bearing"),
                    int(spot.get("Points", 0) or 0),
                    str(spot.get("Multiplier1", "") or ""),
                    str(spot.get("Multiplier2", "") or ""),
                    str(spot.get("Multiplier3", "") or ""),
                    int(bool(spot.get("IsMultiplier1", False))),
                    int(bool(spot.get("IsMultiplier2", False))),
                    int(bool(spot.get("IsMultiplier3", False))),
                    int(bool(spot.get("IsDupe", False))),
                    int(bool(spot.get("IsInvalid", False))),
                    int(bool(spot.get("IsMarked", False))),
                ),
            )
            inserted = self.cursor.rowcount > 0
            self.db.commit()
        except sqlite3.IntegrityError:
            inserted = False
        if inserted:
            self.changed.emit()

    def clear_multipliers(self, contact: dict, mults) -> bool:
        """Clear the new-mult flag on spots that match a just-logged contact.

        Each slot is cleared over the columns the contest counts it per
        (``MultInfo.per``): nothing for a global multiplier, Band, Mode, or
        both.  A specific digital QSO also clears the generic DIGI spots.
        Returns whether any row changed.
        """
        band = float(contact.get("Band", 0.0) or 0.0)
        mode = normalize_mode(contact.get("Mode", ""))
        changed = False
        for slot, mult in enumerate(list(mults)[:3], start=1):
            if mult.value in (None, ""):
                continue
            where = [f"Multiplier{slot} = ?"]
            params = [str(mult.value)]
            if "Band" in mult.per:
                where.append("band = ?")
                params.append(band)
            if "Mode" in mult.per:
                modes = logged_mode_clears(mode)
                if not modes:
                    continue
                where.append(f"mode IN ({', '.join('?' for _ in modes)})")
                params.extend(modes)
            self.cursor.execute(
                f"update spots set IsMultiplier{slot} = 0 "
                f"where {' and '.join(where)}",
                tuple(params),
            )
            changed = changed or self.cursor.rowcount > 0
        self.db.commit()
        if changed:
            self.changed.emit()
        return changed

    def refresh_dupes(self, contest, contact: dict) -> None:
        """Recompute ``IsDupe`` and ``Points`` on the spots for a call just logged.

        The bandmap asks whether a spot is a dupe now, so every spot for the
        call is checked with the current time rather than its own timestamp.
        A spot that has just become a dupe scores nothing, so the two answers
        are written together.
        """
        main = self.main_window
        call = contact.get("Call", "")
        if contest is None or not call:
            return
        stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
        mode = normalize_mode(contact.get("Mode", ""))
        self.cursor.execute("select rowid, * from spots where callsign = ?", (call,))
        rows = self.cursor.fetchall()
        changed = False
        for row in rows:
            band = row.get("band")
            if band is None:
                band = khz2banddef(row.get("freq", 0), unknown_band=True).band_mhz
            spot_mode = row.get("mode") or mode
            context = {"Call": call, "Band": band, "Mode": spot_mode, "TS": stamp}
            if main is None:
                # No window to build a ContactInfo from; the dupe answer is
                # still available from the contest itself.
                values = [
                    (
                        "IsDupe",
                        int(
                            bool(
                                contest.is_dupe(call, band, spot_mode, contact=context)
                            )
                        ),
                    )
                ]
            else:
                info = contact_info.build(
                    main,
                    contest,
                    call,
                    band=band,
                    mode=spot_mode,
                    context=context,
                )
                values = [("IsDupe", int(info.is_dupe)), ("Points", int(info.points))]
            for column, value in values:
                if row.get(column) != value:
                    self.cursor.execute(
                        f"update spots set {column} = ? where rowid = ?",
                        (value, row["rowid"]),
                    )
                    changed = True
        self.db.commit()
        if changed:
            self.changed.emit()

    def set_marked(
        self,
        rowid: int,
        callsign: str,
        freq: float,
        marked: bool = True,
    ) -> None:
        """Mark or unmark the spot the operator right-clicked.

        The timestamp is left alone: marking only protects the row from
        aging and from being displaced.  Unmarking returns it to the normal
        aging rules.
        """
        self.cursor.execute(
            "update spots set IsMarked = ?, spotter = ? "
            "where rowid = ? and callsign = ? and freq = ?",
            (
                int(bool(marked)),
                self.settings.get("current_op", ""),
                rowid,
                callsign,
                freq,
            ),
        )
        changed = self.cursor.rowcount > 0
        self.db.commit()
        if changed:
            self.changed.emit()

    def confirm(self, rowid: int, callsign: str, freq: float) -> None:
        """Refresh a spot's timestamp and clear its frequency band.

        Other non-marked spots within ``CLEAR_FREQ`` go away; marked spots,
        including the confirmed one, are never removed.
        """
        now = datetime.now(UTC).isoformat(" ")[:19]
        self.cursor.execute(
            "update spots set ts = ?, spotter = ? "
            "where rowid = ? and callsign = ? and freq = ?",
            (now, self.settings.get("current_op", ""), rowid, callsign, freq),
        )
        confirmed = self.cursor.rowcount > 0
        if confirmed:
            self.cursor.execute(
                "delete from spots where freq between ? and ? "
                "and IsMarked = 0 and rowid != ?",
                (freq - CLEAR_FREQ, freq + CLEAR_FREQ, rowid),
            )
        self.db.commit()
        if confirmed:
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

    def getspotsinband(self, start: float, end: float, level: int = 0) -> list:
        """
        Returns spots in a list of dicts where the spotted frequency
        is in the range defined, in ascending order of frequency and callsign.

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
        predicate = _level_predicate(level)
        self.cursor.execute(
            "select rowid, * from spots where freq >= ? and freq <= ? "
            f"and (IsMarked = 1 or ({predicate})) "  # always show marked spots
            "order by freq ASC, callsign ASC;",
            (start, end),
        )
        return self.cursor.fetchall()

    def getspots_for_list(self, level: int = 0, sort: str = "frequency") -> list:
        """Spots from all bands, filtered by visibility level and sorted."""
        predicate = _level_predicate(level)
        order = SPOT_SORT_ORDER.get(sort, SPOT_SORT_ORDER["frequency"])
        self.cursor.execute(
            "select rowid, * from spots where "
            f"(IsMarked = 1 or ({predicate})) "  # always show marked spots
            f"order by IsMarked DESC, {order};"  # marked spots first
        )
        return self.cursor.fetchall()

    def get_new_mult_spot_counts(self, slot: int) -> list:
        """Return new-mult spot counts grouped by value, band, and mode."""
        if slot not in (1, 2, 3):
            return []
        column = f"Multiplier{slot}"
        self.cursor.execute(
            f"select {column} as mult, band, mode, count(*) as count "
            f"from spots where IsMultiplier{slot} = 1 "
            f"group by {column}, band, mode;"
        )
        return self.cursor.fetchall()

    def get_new_mult_spot(
        self, slot: int, value, band=None, modes=None
    ) -> dict | None:
        """Return the newest new-mult spot for a multiplier cell."""
        if slot not in (1, 2, 3):
            return None
        column = f"Multiplier{slot}"
        where = [f"{column} = ?", f"IsMultiplier{slot} = 1"]
        params = [str(value)]
        if band is not None:
            where.append("band = ?")
            params.append(float(band))
        mode_list = tuple(modes or ())
        if mode_list:
            where.append(f"mode IN ({', '.join('?' for _ in mode_list)})")
            params.extend(mode_list)
        self.cursor.execute(
            f"select * from spots where {' and '.join(where)} "
            "order by ts desc limit 1;",
            tuple(params),
        )
        return self.cursor.fetchone()

    def get_spot_by_rowid(self, rowid: int) -> dict | None:
        """Return the current row for *rowid*, or None if it is gone."""
        self.cursor.execute("select rowid, * from spots where rowid = ?;", (rowid,))
        return self.cursor.fetchone()

    def get_spot(self, callsign: str, freq: float) -> dict | None:
        """Return the newest spot for *callsign* at *freq*, or None."""
        self.cursor.execute(
            "select rowid, * from spots where callsign = ? and freq = ? "
            "order by rowid DESC limit 1;",
            (callsign, freq),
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

    def delete_spot(self, rowid: int, callsign: str, freq: float) -> None:
        """
        Delete one spot, identified by rowid and guarded by call and frequency.
        """
        self.cursor.execute(
            "delete from spots where rowid = ? and callsign = ? and freq = ?",
            (rowid, callsign, freq),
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
            "delete from spots where ts < datetime('now', ?) and IsMarked = 0;",
            (f"-{minutes} minutes",),
        )
        changed = self.cursor.rowcount > 0
        logger.debug("%d spots aged out", self.cursor.rowcount)
        self.db.commit()
        if changed:
            logger.debug("Notifying bandmap about changes")
            self.changed.emit()

    def delete_marks(self) -> None:
        """Delete marked spots."""
        self.cursor.execute("delete from spots where IsMarked = 1;")
        changed = self.cursor.rowcount > 0
        self.db.commit()
        if changed:
            self.changed.emit()

    def dump(self) -> None:
        """Dump the Spots database for debugging"""

        self.cursor.execute("select * from spots order by freq")
        for row in self.cursor.fetchall():
            print(row)
