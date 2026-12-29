"""What is known about a callsign, and what the contest makes of it.

The call field, the rotator and the bandmap all want the same facts about a
call: where it is -- the country, the zones, a bearing -- and what the contest
makes of it -- is it a dupe, is it a new multiplier?  :class:`ContactInfo` is
that answer.

A contest builds it with :meth:`not1mm.lib.contest.ContestBase.contact_info`,
which recalls the fields from a previous QSO in this contest, the call history
file and cty.dat, and then asks its own rules about the dupe and the
multipliers.  The recall has to come first: the call history or a previous QSO
can carry the correspondent's grid, and a bearing taken from a real grid beats
one taken from the centre of the DXCC entity.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
import logging

from not1mm.lib.modes import normalize_mode
from not1mm.lib.ham_utility import (
    bearing,
    bearing_with_latlon,
    calculate_wpx_prefix,
    distance,
    distance_with_latlon,
    get_logged_band,
    parse_band,
)

logger = logging.getLogger(__name__)

# A grid shorter than this cannot give a meaningful bearing.
_MIN_GRID = 4


@dataclass(frozen=True)
class MultInfo:
    """One multiplier a call is worth."""

    name: str  # Multiplier1Name, for display
    type: str  # the score page's id
    value: str | None  # the key, when the context can produce one
    is_new: bool  # would be a new multiplier in the log
    per: tuple[str, ...] = field(default=(), compare=False)  # Band/Mode columns


@dataclass(frozen=True)
class ContactInfo:
    """What the call field, the rotator and the bandmap ask about a call."""

    call: str
    prefix: str = ""  # CountryPrefix
    entity: str = ""
    continent: str = ""
    cq_zone: int = 0
    itu_zone: int = 0
    zone: int = 0  # whichever the contest exchanges (its ZoneType)
    grid: str = ""  # the grid the bearing came from; "" = the entity centre
    beam: float | None = None
    distance: float | None = None
    is_dupe: bool = False
    is_invalid: bool = False
    is_myself: bool = False
    reason: str = ""
    points: int = 0  # what the contest scores the contact; 0 for a dupe
    mults: tuple[MultInfo, ...] = ()
    prefill: Mapping[str, str] = field(default_factory=dict)
    mismatched: frozenset[str] = frozenset()


def usable_grid(grid) -> str:
    """*grid* if it is long enough to give a bearing, else an empty string."""
    text = str(grid or "").strip().upper()
    return text if len(text) >= _MIN_GRID else ""


def bearing_to(station_grid, grid=None, lat=None, lon=None):
    """Bearing and distance from my grid to a grid, or to a latitude/longitude.

    A real grid wins over an entity centre.  cty.dat stores longitudes
    inverted, so the sign is flipped here, as it always was.
    """
    station = usable_grid(station_grid)
    if not station:
        return None, None
    target = usable_grid(grid)
    if target:
        return bearing(station, target), distance(station, target)
    if lat not in (None, "") and lon not in (None, ""):
        return (
            bearing_with_latlon(station, float(lat), -float(lon)),
            distance_with_latlon(station, float(lat), -float(lon)),
        )
    return None, None


def _as_int(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _fill(contact, key, value) -> None:
    """Set ``contact[key]`` from a source, unless it is empty or already set."""
    if value in (None, "", 0):
        return
    if contact.get(key) in (None, ""):
        contact[key] = value


def _zone_of(contact, zone_type) -> int:
    """The zone the contest exchanges: CQ by default, IARU for a few."""
    if zone_type == "IARU":
        return _as_int(contact.get("ITUZone")) or _as_int(contact.get("CQZone"))
    return _as_int(contact.get("CQZone")) or _as_int(contact.get("ITUZone"))


def _norm(value) -> str:
    """Compare exchanges without case or surrounding whitespace."""
    return str(value or "").strip().upper()


# Entry-box names that prefill hooks may return, mapped to the contact
# column whose conflict rule applies. Keep in sync with fields.FIELD_SPECS.
_PREFILL_BOX_COLUMNS = {
    "SNTText": "SNT",
    "RCVText": "RCV",
    "SntNrText": "SentNr",
    "RcvNrText": "NR",
    "Exchange1Text": "Exchange1",
    "MiscText": "MiscText",
    "SectText": "Sect",
    "GridSquareText": "GridSquare",
    "NameText": "Name",
    "CommentText": "Comment",
}


def _prefill_mismatches(prefill, fields, zone_type) -> frozenset[str]:
    """Columns whose recalled exchange disagrees with the database prediction."""
    previous = fields.get("_previous") or {}
    history = fields.get("_history") or {}
    if not previous or not prefill:
        return frozenset()

    mismatched = set()
    predicted_zone = _zone_of(fields, zone_type)
    zone_prediction = str(predicted_zone) if predicted_zone else ""
    prev_zone = previous.get("ZN")
    prev_exchange = previous.get("Exchange1")
    prev_nr = previous.get("NR")
    prev_grid = previous.get("GridSquare")
    prev_sect = previous.get("Sect")
    prev_name = previous.get("Name")

    for prefill_key, value in prefill.items():
        column = _PREFILL_BOX_COLUMNS.get(prefill_key, prefill_key)
        value = _norm(value)
        if not value:
            continue
        if column == "Exchange1":
            if any(
                value == _norm(item) for item in (prev_exchange, prev_zone, prev_nr)
            ):
                predictions = [
                    zone_prediction,
                    history.get("Exch1"),
                    history.get("Loc1"),
                ]
                predictions = [_norm(item) for item in predictions if item]
                if predictions and value not in predictions:
                    mismatched.add(prefill_key)
        elif column == "NR":
            if prev_nr and value == _norm(prev_nr):
                predicted = history.get("Exch1")
                if predicted and value != _norm(predicted):
                    mismatched.add(prefill_key)
        elif column == "Sect":
            if prev_sect and value == _norm(prev_sect):
                predictions = [
                    _norm(item)
                    for item in (history.get("Sect"), history.get("State"))
                    if item
                ]
                if predictions and value not in predictions:
                    mismatched.add(prefill_key)
        elif column == "GridSquare":
            if prev_grid and value == _norm(prev_grid):
                predicted = history.get("Loc1")
                if predicted and value != _norm(predicted):
                    mismatched.add(prefill_key)
        elif column == "Name":
            if prev_name and value == _norm(prev_name):
                predicted = history.get("Name")
                if predicted and value != _norm(predicted):
                    mismatched.add(prefill_key)

    return frozenset(mismatched)


def _recall_from_call(call, contact) -> None:
    """What the callsign itself tells us, before any lookup."""
    _fill(contact, "WPXPrefix", calculate_wpx_prefix(call))


def _recall_cty(parent, call, contact) -> None:
    """Country, continent, zones and the entity centre, from cty.dat."""
    lookup = getattr(parent, "cty_lookup", None)
    if not callable(lookup):
        return
    result = lookup(call)
    if not result:
        return
    item = result.get(next(iter(result)))
    if not item:
        return
    _fill(contact, "CountryPrefix", item.get("primary_pfx", ""))
    _fill(contact, "Continent", item.get("continent", ""))
    _fill(contact, "CQZone", _as_int(item.get("cq")))
    _fill(contact, "ITUZone", _as_int(item.get("itu")))
    if contact.get("_lat") in (None, ""):
        contact["_lat"] = item.get("lat")
        contact["_lon"] = item.get("long")
    if not contact.get("_entity"):
        contact["_entity"] = item.get("entity", "")


def _recall_call_history(parent, call, contact) -> dict:
    """Grid, section, zone and exchange for a known call."""
    if not parent.pref.get("use_call_history", False):
        return {}
    result = parent.database.fetch_call_history(call) or {}
    if not result:
        return {}
    _fill(contact, "GridSquare", result.get("Loc1", ""))
    _fill(contact, "Sect", result.get("Sect", ""))
    _fill(contact, "State", result.get("State", ""))
    _fill(contact, "Name", result.get("Name", ""))
    _fill(contact, "CQZone", _as_int(result.get("CqZone")))
    _fill(contact, "ITUZone", _as_int(result.get("ITUZone")))
    _fill(contact, "NR", result.get("Exch1", ""))
    _fill(contact, "Exchange1", result.get("Exch1", ""))
    _fill(contact, "MiscText", result.get("Misc", ""))
    return result


def _recall_previous_qso(parent, call, contact) -> dict:
    """Whatever this contest already logged for the same station."""
    result = parent.database.fetch_previous_qso(call) or {}
    if not result:
        return {}
    for key in (
        "GridSquare",
        "Sect",
        "State",
        "NR",
        "Exchange1",
        "MiscText",
        "Name",
        "ZN",
    ):
        _fill(contact, key, result.get(key))
    return result


def recall(parent, call, zone_type="CQ", band=None, mode=None) -> dict:
    """The best-known contact fields for *call*, from every source.

    In order of authority: a previous QSO in this contest, the call history
    file, then cty.dat.  Returns a contact-shaped dict, plus the private
    ``_lat``/``_lon``/``_entity`` the bearing and the display need, and the
    raw previous/call-history rows used to flag a conflicting exchange.
    """
    contact = {"Call": call}
    _recall_from_call(call, contact)
    contact["_previous"] = _recall_previous_qso(parent, call, contact)
    contact["_history"] = _recall_call_history(parent, call, contact)
    _recall_cty(parent, call, contact)
    if contact.get("ZN") in (None, ""):
        contact["ZN"] = _zone_of(contact, zone_type)
    return contact


def station_facts(lookup, station) -> dict:
    """The station row with the country facts the scoring rules read.

    The station editor already fills the entity and both zones as the
    operator types their own call, so only the primary prefix and the
    continent are missing.  Built when the station is loaded or edited; a
    caller with a bare station row can use this to complete it.
    """
    info = dict(station or {})
    call = str(info.get("Call", "") or "").upper()
    if not call or lookup is None:
        return info
    result = lookup(call)
    item = (result.get(next(iter(result))) if result else None) or {}
    for key, value in (
        ("CountryPrefix", item.get("primary_pfx", "")),
        ("Continent", item.get("continent", "")),
        ("CQZone", item.get("cq", "")),
        ("ITUZone", info.get("IARUZone") or item.get("itu", "")),
        ("_entity", item.get("entity", "")),
    ):
        if info.get(key) in (None, ""):
            info[key] = value
    return info


def current_band_mode(parent, band=None, mode=None):
    """Fill in the band and mode from the rig when the caller has none.

    A band given by the caller is canonicalised: ``"20m"`` and ``"14.0"`` both
    become the MHz value ``DXLOG.Band`` stores.
    """
    radio = getattr(parent, "radio_state", {}) or {}
    if band in (None, "", 0):
        band = float(get_logged_band(str(radio.get("vfoa", 0.0))))
    else:
        band = parse_band(band) or band
    if mode is None:
        mode = radio.get("mode", "")
    return band, mode


def recall_prefill(parent, contest, call, band=None, mode=None, entry=None):
    """The prefill map and disputed columns for *call*, without scoring."""
    zone_type = "CQ" if contest is None else contest.ZoneType
    if parent is None or getattr(parent, "database", None) is None:
        fields = {"Call": call}
    else:
        fields = recall(parent, call, zone_type, band, mode)
    fields = dict(fields)
    if band is None:
        band = fields.get("Band")
    if mode is None:
        mode = fields.get("Mode")
    band, mode = current_band_mode(parent, band, mode)
    mode = normalize_mode(mode)
    fields.setdefault("Call", call)
    fields["Band"] = band
    fields["Mode"] = mode
    prefill = {}
    if contest is not None:
        prefill = contest.prefill_contact(call, band, mode, fields, entry=entry) or {}
        fields.update(prefill)
    mismatched = _prefill_mismatches(prefill, fields, zone_type)
    return prefill, mismatched


def fill_country_facts(parent, call, contact, zone_type: str = "CQ") -> None:
    """Fill missing country facts in *contact* from cty.dat, in place."""
    facts = {}
    _recall_cty(parent, call, facts)
    for key in ("CountryPrefix", "Continent"):
        value = facts.get(key)
        if value not in (None, "") and contact.get(key) in (None, ""):
            contact[key] = value
    zone = _zone_of(facts, zone_type)
    if zone and contact.get("ZN") in (None, "", 0):
        contact["ZN"] = zone


def build(
    parent, contest, call, band=None, mode=None, contact=None, context=None, entry=None
) -> ContactInfo:
    """Assemble a :class:`ContactInfo` for *call*.

    *contest* supplies the recall, the prefill hook, the dupe/validity answers
    and the multipliers.  With no contest at all there is still the country
    and the bearing.

    *context* overlays extra fields on the recalled contact, for a caller that
    has data the recall cannot supply -- a spot's own timestamp, for example.

    A supplied *contact* is copied as it is: it is not written back to, and
    prefill is not applied.  Missing country facts are filled from cty.dat so
    a rule reading ``CountryPrefix``/``Continent`` sees them on the contact.
    """
    zone_type = "CQ" if contest is None else contest.ZoneType
    if contact is not None:
        fields = dict(contact)
    elif parent is None or getattr(parent, "database", None) is None:
        fields = {"Call": call}
    else:
        fields = recall(parent, call, zone_type, band, mode)
    if context:
        for key, value in context.items():
            fields.setdefault(key, value)
    if contact is not None:
        _recall_cty(parent, call, fields)
        if fields.get("ZN") in (None, "", 0):
            zone = _zone_of(fields, zone_type)
            if zone:
                fields["ZN"] = zone

    # An explicit band/mode wins, then the contact/spot, then the rig.
    if band is None:
        band = fields.get("Band")
    if mode is None:
        mode = fields.get("Mode")
    band, mode = current_band_mode(parent, band, mode)
    mode = normalize_mode(mode)

    fields.setdefault("Call", call)
    fields["Band"] = band
    fields["Mode"] = mode
    prefill = {}
    if contest is not None and contact is None:
        prefill = contest.prefill_contact(call, band, mode, fields, entry=entry) or {}
        fields.update(prefill)
    mismatched = _prefill_mismatches(prefill, fields, zone_type)

    station = getattr(parent, "station", None) or {}
    if contest is None:
        is_dupe, is_invalid, reason = False, False, ""
    else:
        is_dupe = contest.is_dupe(call, band, mode, contact=fields, entry=entry)
        is_invalid, reason = contest.contact_is_invalid(
            call, band, mode, fields, is_dupe=is_dupe
        )
    station_call = station.get("Call", "")
    is_myself = bool(station_call) and call == station_call
    if is_myself:
        is_invalid, reason = True, "Myself"
    if contest is None:
        points, mults = 0, ()
    else:
        # A dupe or invalid contact is not scored, so there is no need to ask
        # the rule.
        points = 0 if is_invalid or is_dupe or is_myself else contest.points(fields)
        # Some multipliers (ARRL DX) only count on a contact that scored, and
        # read the logged contact's Points column.
        fields["Points"] = points
        # We still want the mult values, but the mult is never new
        mults = contest.contact_mults(
            fields, is_invalid=is_invalid or is_dupe or is_myself
        )

    grid = fields.get("GridSquare", "")
    beam, kilometers = bearing_to(
        station.get("GridSquare", ""),
        grid,
        fields.get("_lat"),
        fields.get("_lon"),
    )

    info = ContactInfo(
        call=call,
        prefix=fields.get("CountryPrefix", ""),
        entity=fields.get("_entity", ""),
        continent=fields.get("Continent", ""),
        cq_zone=_as_int(fields.get("CQZone")),
        itu_zone=_as_int(fields.get("ITUZone")),
        zone=_as_int(fields.get("ZN")),
        grid=usable_grid(grid),
        beam=beam,
        distance=kilometers,
        is_dupe=is_dupe,
        is_invalid=is_invalid,
        is_myself=is_myself,
        reason=reason,
        points=points,
        mults=mults,
        prefill=prefill,
        mismatched=mismatched,
    )
    logger.debug(f"call={call} band={band} mode={mode} {str(info)}")
    return info


def apply(contact: dict, info: ContactInfo) -> None:
    """Write the derived contact columns from *info* into *contact*.

    The contact row is the persisted shape; ContactInfo is the answer computed
    from it.  This keeps the points and ``IsMultiplierN`` flags in step with
    the same lookup that produced *info*, including zeroing them for dupes,
    invalid contacts and our own call.
    """
    for key, value in (
        ("CountryPrefix", info.prefix),
        ("Continent", info.continent),
        ("ZN", info.zone),
    ):
        if value not in (None, "", 0) and contact.get(key) in (None, "", 0):
            contact[key] = value

    contact["Points"] = (
        0 if info.is_invalid or info.is_dupe or info.is_myself else int(info.points)
    )
    for slot in (1, 2, 3):
        contact[f"IsMultiplier{slot}"] = 0
    if info.is_invalid or info.is_dupe or info.is_myself:
        return
    for slot, mult in enumerate(info.mults, start=1):
        if slot > 3:
            break
        contact[f"IsMultiplier{slot}"] = int(bool(mult.is_new))
