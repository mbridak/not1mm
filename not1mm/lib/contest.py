"""The base class every contest plugin is built on.

A contest plugin used to be a *module* of functions whose first argument was
the main window -- ``points(self)``, ``cabrillo(self, encoding)`` and so on,
with the same two hundred lines of Cabrillo boilerplate copied into every one
of them.  A contest is now a ``class Contest(ContestBase)`` that declares only
what is different about that contest; everything else lives here, so the class
is as short as the difference really is.

Attribute names follow the N1MM User Defined Contest (UDC) file format where
the concept exists there:
https://n1mmwp.hamdocs.com/appendices/udc-editor/
so that a .udc file can later be turned into the same kind of object without
inventing a second vocabulary for the same things.  Knobs with no UDC
equivalent (the ESM hooks) keep plain names.

Three names, three jobs:

* ``DisplayName`` is what the application shows: the contest picker and the
  window title.
* ``CabrilloName`` is the sponsor's name for the contest, and so the Cabrillo
  ``CONTEST:`` value, the ADIF ``CONTEST_ID``, the base of the log filenames
  and what a contact row records.
* ``BaseName`` is the stem of the file the contest is defined in --
  ``not1mm/plugins/<basename>.py`` or ``<basename>.udc``.  That is the
  identifier the database keeps (``ContestInstance.ContestName``) and the
  directory the contest's macro files live in
  (``~/.local/share/not1mm/<basename>``), because it is the one name two
  definitions cannot share.
* ``SortOrder`` is where the contest sits in the New Contest picker.  Lower
  comes first; contests with the same order are listed by display name.

The old spellings -- ``name``, ``cabrillo_name``, ``mode``, ``dupe_type``,
``columns`` -- are still readable through the aliases below, so nothing in the
application had to change at the same time.

A plugin's class is instantiated once with the main window::

    self.contest = load_contest(name, self)
    self.contest.init_contest()

and reaches the window through ``self.parent``.
"""

from __future__ import annotations

import datetime
import importlib
import json
import logging
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from not1mm import fsutils
from not1mm.lib import (
    cabrillostring,
    contact_info,
    plugin_common,
    points_rules,
    sections,
    version,
)
from not1mm.lib.ham_utility import (
    band_mhz_of,
    calculate_wpx_prefix,
    get_not1mm_band,
)
from not1mm.lib.fields import (
    DEFAULT_ENTRY_WINDOW,
    FIELD_SPECS,
    parse_entry_window_info,
)
from not1mm.lib.modes import default_cabrillo_mode, normalize_mode
from not1mm.lib.plugin_common import gen_adif, get_points

logger = logging.getLogger(__name__)

# Where contests are defined.
PACKAGE_PATH = Path(__file__).resolve().parent.parent
PLUGIN_PATH = PACKAGE_PATH / "plugins"


def _mult_sort_key(value: str):
    text = str(value)
    return (0, int(text), text) if text.isdigit() else (1, 0, text.upper())


def _sorted_mult_values(values) -> tuple[str, ...]:
    """Deduplicated multiplier values in natural numeric/alpha order."""
    return tuple(
        sorted(
            {str(value) for value in values if value not in (None, "")},
            key=_mult_sort_key,
        )
    )


@lru_cache(maxsize=1)
def _cty_country_prefixes() -> tuple[str, ...]:
    """Every primary prefix in cty.dat, for enumerating country multipliers."""
    try:
        with open(fsutils.APP_DATA_PATH / "cty.json", "rt", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError, TypeError):
        return ()
    prefixes = {
        str(item.get("primary_pfx", "")).upper()
        for item in data.values()
        if isinstance(item, dict) and item.get("primary_pfx")
    }
    return _sorted_mult_values(prefixes)


def entry_edit(parent, name):
    """The line edit for *name*, on a window that has Fields.

    ``name`` is a box name (``Exchange1Text``) or ``callsign``.  Returns None
    where the contest has no such box.
    """
    fields = getattr(parent, "fields", None)
    if fields is not None:
        return fields.edit(name)
    return getattr(parent, name, None)


# -- UDC QsoErrorString -----------------------------------------------------
# N1MM's QsoErrorString validates a box before a QSO is logged.  The syntax is
# a comma-separated list of specs; a spec is "Box_Rule", or a bare rule for
# the exchange box.  We use the part that answers "is the exchange there?"
# to drive ESM: the boxes a spec names with a rule that rejects empty are the
# exchange ESM waits for.  (UDC documents Any/Numeric only for
# Exchange1Text/MiscText/CommentText/NameText, and RcvNrText for the two Any
# variants; a rule on SntNrText is a not1mm extension, understood here but not
# by N1MM.)
_GRID_RE = re.compile(r"^[A-R]{2}[0-9]{2}([A-X]{2})?$", re.IGNORECASE)
_QSO_RULES = {
    "any": ("any", True),
    "any_not_empty": ("any", False),
    "numeric": ("numeric", True),
    "numeric_not_empty": ("numeric", False),
    "grid": ("grid", False),
}
_QSO_BOXES = tuple(sorted((*FIELD_SPECS, "CallSignText"), key=len, reverse=True))


@dataclass(frozen=True)
class QsoRule:
    """One QsoErrorString check: a box, a shape, and whether empty is allowed."""

    box: str
    kind: str  # "any", "numeric", "grid" or "list"
    allow_empty: bool
    codes: frozenset[str] | None = None  # for kind "list"

    def accepts(self, text: str) -> bool:
        text = str(text)
        if not text.strip():
            return self.allow_empty
        if self.kind == "numeric":
            return text.strip().isdigit()
        if self.kind == "grid":
            return bool(_GRID_RE.match(text.strip()))
        if self.kind == "list":
            return text.strip().upper() in (self.codes or frozenset())
        return True


def parse_qso_error_string(value: str | None, default_box: str) -> tuple[QsoRule, ...]:
    """Parse UDC's ``QsoErrorString`` into rules.

    ``None`` means the contest did not declare one: the old single-exchange-box
    check is kept.  ``""`` means "do not check" (UDC's wording) -- no rules, so
    ESM has no completeness requirement.
    """
    if value is None:
        return (QsoRule(default_box, "any", False),)
    specs = [part.strip() for part in str(value).split(",") if part.strip()]
    rules = []
    for spec in specs:
        box = default_box
        rule_text = spec
        for name in _QSO_BOXES:
            if spec.startswith(f"{name}_"):
                box = name
                rule_text = spec[len(name) + 1 :]
                break
        rule = rule_text.strip()
        # A .sec list name may be followed by "_or_Empty" or "_not_Empty".
        # None means "whatever the rule's own default is".
        allow_empty = None
        for suffix, empty in (("_or_empty", True), ("_not_empty", False)):
            if rule.casefold().endswith(suffix):
                rule = rule[: -len(suffix)].rstrip()
                allow_empty = empty
                break
        try:
            kind, default_empty = _QSO_RULES[rule.lower()]
        except KeyError:
            section = sections.load_sec(rule)
            if section is None:
                raise ValueError(
                    f"QsoErrorString: unknown rule {rule_text!r} in {spec!r}"
                ) from None
            rules.append(QsoRule(box, "list", bool(allow_empty), section.codes))
            continue
        rules.append(
            QsoRule(box, kind, default_empty if allow_empty is None else allow_empty)
        )
    return tuple(rules)


# The log window columns almost every contest starts from.
#
# A UDC's LogInfo names only the *extras*; the loader always adds the base
# columns (date/time, Call, frequency, Mode) in not1mm/lib/parse_udc.py.  A
# plugin still lists the whole row here, and a few leave Mode out, so the same
# contest can show a different log display depending on where it came from.
# Shrinking these to the extras, the way a UDC does, is a later change.
LOG_INFO = [
    "YYYY-MM-DD HH:MM:SS",
    "Call",
    "Freq",
    "Snt",
    "Rcv",
    "SentNr",
    "RcvNr",
    "PTS",
]


# -- the multiplier vocabulary ---------------------------------------------
# UDC's ``MultSqlString`` names a kind of multiplier; each is a key computed
# from a logged contact.  A name maps to the SQL expression that computes it
# and to the Python equivalent, so counting the log and marking a contact as it
# is typed cannot drift apart.
def _last_letter(contact) -> str:
    """The last character of the worked callsign (OK1WC's multiplier).

    This expression is more strict than the SQL counterpart so the "new mult"
    indicator doesn't light up while the callsign being typed is obviously not
    complete yet. The rule requires at least one digit (that is not the first
    char) and a letter, and end in a letter or digit.
    """
    call = str(contact.get("Call", ""))
    if re.search(r".[0-9][A-Z]", call) and call[-1:].isalnum():
        return call[-1:]
    return ""


def _column(name: str):
    return lambda contact: contact.get(name, "")


def _first(name: str, length: int):
    return lambda contact: str(contact.get(name, ""))[:length]


MULT_KEYS = {
    "CountryPrefix": ("CountryPrefix", _column("CountryPrefix")),
    "WPXPrefix": ("WPXPrefix", _column("WPXPrefix")),
    "Section": ("Sect", _column("Sect")),
    "Sect": ("Sect", _column("Sect")),  # UDC spells the *name* this way
    "Grid": ("substr(GridSquare,1,4)", _first("GridSquare", 4)),
    "GridSquare": ("GridSquare", _column("GridSquare")),
    "SGrid": ("GridSquare", _column("GridSquare")),
    "FIELD": ("substr(GridSquare,1,2)", _first("GridSquare", 2)),
    "CallSign": ("Call", _column("Call")),
    "LASTLETTER": ("substr(Call,-1)", _last_letter),
    "Misc": ("MiscText", _column("MiscText")),
    "Comment": ("Comment", _column("Comment")),
    "Exchange": ("Exchange1", _column("Exchange1")),
    # The received exchange, which UDC has no name for.  Many domestic
    # contests key a multiplier on it, and it is the province or county codes
    # rather than the serial numbers that count -- see the ARI contests.
    "NR": ("NR", _column("NR")),
    "CQZONE": ("ZN", _column("ZN")),
    "IARUZONE": ("MiscText", _column("MiscText")),
    "2LPREFIX": ("substr(MiscText,1,2)", _first("MiscText", 2)),
}

# UDC IsMultPer: what a key is counted per.  (0 is "no multipliers".)
MULT_PER_COLUMNS = {0: (), 1: ("Band",), 2: ("Mode",), 3: ("Band", "Mode"), 4: ()}


# UDC's MultiplierBands: which bands a multiplier counts on.  0 means "no
# restriction" (the default for a plugin; a UDC defaults to 1).
def _band_set(*names) -> tuple:
    """MHz values for band names, from ham_utility's canonical table."""
    return tuple(get_not1mm_band(name) for name in names)


MULTIPLIER_BANDS = {
    1: _band_set("160m", "80m", "40m", "20m", "15m", "10m"),
    2: _band_set("160m", "80m", "60m", "40m", "30m", "20m", "17m", "15m", "12m", "10m"),
    3: _band_set("160m", "80m", "40m", "20m", "15m", "10m", "6m", "2m"),
    4: _band_set(
        "6m", "4m", "2m", "1.25m", "70cm", "33cm", "23cm", "13cm", "9cm", "6cm", "3cm"
    ),
}
_CONTINENT_CODES = frozenset({"AF", "AS", "EU", "NA", "SA", "OC", "AN"})


def _split_mult_values(tokens) -> tuple:
    """Split filter tokens into (country prefixes, continent codes)."""
    prefixes = tuple(token for token in tokens if token not in _CONTINENT_CODES)
    continents = tuple(token for token in tokens if token in _CONTINENT_CODES)
    return prefixes, continents


def _sql_values(values) -> str:
    """A comma-separated SQL list of quoted strings."""
    return ", ".join("'" + str(value).replace("'", "''") + "'" for value in values)


# The multiplier ids the real-time score page (Contest Online ScoreBoard)
# understands, from the declared type.  It knows exactly seven: zone, country,
# state, gridsquare, wpxprefix, prefix and hq.
RTC_MULT_TYPES = {
    "CountryPrefix": "country",
    "WPXPrefix": "wpxprefix",
    "Section": "state",
    "Sect": "state",
    "Grid": "gridsquare",
    "GridSquare": "gridsquare",
    "SGrid": "gridsquare",
    "FIELD": "gridsquare",
    "CQZONE": "zone",
    "IARUZONE": "hq",
    "2LPREFIX": "prefix",
    "CallSign": "state",  # COS files "unique calls" under state
    "LASTLETTER": "wpxprefix",  # ... and OK1WC's suffix letter under wpxprefix
    "Misc": "state",
    "Exchange": "state",
    "NR": "state",  # ... and the received province/serial under state
}


def dupe_result(
    database,
    dupe_type: int,
    call: str,
    band,
    mode: str,
    specific=None,
    contact=None,
    entry=None,
) -> bool:
    """Is *call* a dupe on *band*/*mode*, per UDC's ``DupeType``.

    ``1`` all bands, ``2`` each band, ``3`` each band and mode, ``4`` never,
    ``5`` the contest decides (*specific* is its ``specific_contest_check_dupe``).
    """
    if dupe_type == 1:
        result = database.check_dupe(call)
    elif dupe_type == 2:
        result = database.check_dupe_on_band(call, band)
    elif dupe_type == 3:
        result = database.check_dupe_on_band_mode(call, band, mode)
    elif dupe_type == 5 and specific is not None:
        result = specific(call, contact=contact, entry=entry)
    else:  # 4, and anything unknown
        return False
    return bool(result.get("isdupe", False))


def period_key(ts, period_minutes: int, anchor=(0, 0)) -> str:
    """The ``yyyy-mm-dd hh:mm`` start of the UTC period containing *ts*.

    The default anchor is midnight, so periods that divide an hour (15, 30,
    60 minutes) line up automatically.  Longer blocks pass their anchor, for
    example ``anchor=(1, 0)`` for John Moyle's 3-hour blocks from 01:00 UTC.
    """
    if period_minutes <= 0:
        return ""
    try:
        moment = datetime.datetime.strptime(str(ts), "%Y-%m-%d %H:%M:%S")
        anchor_hour, anchor_minute = anchor
    except (TypeError, ValueError):
        return ""
    base = moment.replace(
        hour=anchor_hour, minute=anchor_minute, second=0, microsecond=0
    )
    if moment < base:
        base -= datetime.timedelta(days=1)
    elapsed = int((moment - base).total_seconds() // (period_minutes * 60))
    period_start = base + datetime.timedelta(minutes=elapsed * period_minutes)
    return period_start.strftime("%Y-%m-%d %H:%M")


def period_dupe_check(
    parent, call: str, period_minutes: int, contact=None, anchor=(0, 0), entry=None
) -> dict:
    """Dupe check for a contest split into fixed UTC periods.

    A contact is a dupe only against the same call, band and mode logged in
    the same period.  The contact's own timestamp is used when it has one, so
    a re-scored or imported log is judged against the clock it was logged on;
    a spot passes itself as *contact*, giving the rule its own band, mode and
    time.
    """
    contact = contact or (entry.contact if entry is not None else {})
    band = contact.get("Band", "")
    mode = normalize_mode(contact.get("Mode") or parent.radio_state.get("mode", ""))
    ts = str(contact.get("TS", "") or "")
    if not ts:
        ts = plugin_common.contest_time(contact).strftime("%Y-%m-%d %H:%M:%S")
    key = period_key(ts, period_minutes, anchor)
    if not key:
        return parent.database.check_dupe_on_band_mode(call, band, mode)
    return parent.database.check_dupe_on_period_mode(call, band, mode, key)


def output_cabrillo_line(line_to_output, ending, file_descriptor, file_encoding):
    """Write one Cabrillo line, re-encoded through *file_encoding*.

    A bare ``print`` to the file would fail on operators whose name is not
    ASCII in the chosen encoding; this drops what cannot be encoded instead of
    dying half way through the log.
    """
    print(
        line_to_output.encode(file_encoding, errors="ignore").decode(),
        end=ending,
        file=file_descriptor,
    )


def contest_picker_label(display_name: str, cabrillo_name: str) -> str:
    """How the New Contest picker names a contest.

    ``DisplayName`` alone when it and the Cabrillo name are the same bar case,
    spaces and dashes -- "CQ WPX CW" needs no "(CQ-WPX-CW)" after it.  Where
    they really differ, the Cabrillo name goes in parentheses, because that is
    what the sponsor's log checker will see: "ARI International DX (ARI-DX)".
    """

    def fold(name: str) -> str:
        return name.casefold().replace(" ", "").replace("-", "")

    if not display_name:
        return cabrillo_name
    if not cabrillo_name or fold(display_name) == fold(cabrillo_name):
        return display_name
    return f"{display_name} ({cabrillo_name})"


class ContestBase:
    """Common behaviour of a contest plugin.

    Subclasses set the attributes below and override the handful of methods
    that are genuinely contest-specific: :meth:`points`,
    :meth:`set_contact_vars`, :meth:`cabrillo_qso_line`, and the multiplier
    methods when the contest has multipliers.
    """

    # -- identity (UDC [Contest] names) -------------------------------------
    DisplayName = None  # "CQ WPX CW"; shown, and used as a directory name
    CabrilloName = None  # "CQ-WPX-CW"; the Cabrillo CONTEST: value
    # N1MM's hand-coded QSO line: "SNT, 4, SentNr, 4, CallSign, 13, ...".
    # When set, it replaces the layout cabrillo_qso_line() would otherwise use.
    CabrilloString = ""
    # Where the contest goes in the New Contest picker: lower first, then by
    # display name.  General Logging sets 50 to keep the non-contest mode at
    # the top of the list.
    SortOrder = 100
    # The identifier: the stem of the file this contest is defined in, e.g.
    # "cq_wpx_cw" for not1mm/plugins/cq_wpx_cw.py or "MWC" for MWC.udc.  The
    # loader sets it; it is what the database, the macro directory and the
    # logs use.
    BaseName = None
    EXCHANGE_HINT = ""  # placeholder in the New Contest dialog
    # The sent exchange, as a template.  A contest that always sends one thing
    # (a serial, a zone) declares it; the operator's value in the contest setup
    # wins and this is only the fallback.  It is expanded by process_macro(), so
    # "#" is the next serial number and "{MYGRID}"/"{MYCALL}" are the operator's
    # -- but it must not use "{HISCALL}"/"{OTHER1}"/"{OTHER2}", which mean
    # nothing before a contact is under way.  (UDC spells the serial marker
    # "001"; both are accepted, "#" is the one we write.)
    DefaultContestExchange = ""
    SOAPBOX_HINT = ""
    Mode = "BOTH"  # CW SSB BOTH RTTY
    DupeType = 2  # 1 contest, 2 band, 3 band+mode, 4 none, 5 plugin decides
    # Fixed UTC period for a time-blocked dupe rule; None means none.  The
    # default anchor is midnight, so 15/30/60-minute periods line up with the
    # hour.  Longer blocks set their own anchor.
    PeriodMinutes = None
    PeriodAnchor = (0, 0)
    _current_period = None
    # A sliding-window rule needs its spot dupe flags rebuilt every minute.
    RefreshDupesEveryMinute = False
    # ADIF's CONTEST_ID, where it is not the Cabrillo name.  ADIF wants the
    # sponsor's contest id, which is the Cabrillo name for every contest we
    # have, so no plugin sets this.
    ADIFContestID = None

    # -- entry window -------------------------------------------------------
    # The entry window is built from the boxes this contest declares:
    # N1MM's EntryWindowInfo, a flat name/width list, and FrameText with one
    # label per box in the same order:
    #
    #     EntryWindowInfo = ("SNTText", 450, "RCVText", 450,
    #                        "SntNrText", 625, "RcvNrText", 625)
    #     FrameText       = ("SNT", "RCV", "SentNR", "RcvNR")
    #
    # The box names are the way plugin code reaches the widgets through
    # parent.fields (fields.Exchange1Text.text()); see not1mm/lib/fields.py.
    #
    # Focus leaves a field on either of two keys:
    #
    #   TAB    every field the contest shows, in the window's own order
    #          (callsign first).  Qt's own focus chain does this now, and
    #          skips a hidden field by itself.
    #   SPACE  the next field, like TAB -- except where the space is part of
    #          the text: a box whose FieldSpec says a space is data
    #          (CommentText) or one this contest lists in SpaceKeepsFocus
    #          (a name, a grid, "Name 1010# SPC") keeps the space and the
    #          focus instead of advancing.
    #
    # The boxes this contest declares, in order.
    EntryWindowInfo = DEFAULT_ENTRY_WINDOW
    # One label per box, in the same order; "" leaves a label blank.
    FrameText = ()
    # Screen-reader names, one per box; an empty string uses the box default.
    AccessibleNames = ()
    # Call-history support.  ``HistoryPrefill`` maps entry/contact columns to
    # CALLHISTORY fields (a tuple tries sources in order).  ``HistoryLine`` is
    # the comma-separated template for the history_info widget; empty template
    # hides it and empty fields are omitted.
    HistoryPrefill: dict = {}  # noqa: RUF012
    HistoryLine = (
        "{Call}, {Name}, {Exch1}, {Loc1}, {Loc2}, {Sect}, {State}, "
        "{CK}, {Power}, {CQZone}, {ITUZone}, {Misc}, {UserText}"
    )
    # Where the focus goes once a lookup has run on the callsign.  None means
    # the first exchange box the operator still has to fill: the first box
    # that is neither a report nor the sent-exchange box (which is usually
    # filled for them).
    NextField = None

    # Boxes whose text may contain a space, so SPACE stays in the field
    # instead of advancing.  The FieldSpec default covers CommentText; a
    # contest whose exchange contains spaces (a name, a grid, "Name 1010# SPC")
    # lists its boxes here.
    SpaceKeepsFocus = ()
    # not1mm-specific: parse other_2 into its parts as it is typed, and show
    # them, for a contest whose received exchange is several fields in one
    # textbox (Sweepstakes' "sn prec ck sec").
    call_parse_exchange_on_edit = False

    # -- log window ---------------------------------------------------------
    LogInfo = list(LOG_INFO)

    # -- ESM ----------------------------------------------------------------
    # Which entry field carries the received exchange, and so which field
    # finishes the contact.  None means the last box -- the received
    # exchange in every shape the window has had.
    ESMExchangeField = None
    # UDC's QsoErrorString: which boxes must hold something before the contact
    # can be finished, e.g.
    #     "SntNrText_Any_not_Empty, RcvNrText_Any_not_Empty"
    # None (not declared) keeps the single ESMExchangeField check; "" means no
    # check at all (UDC's "do not check"), so ESM logs as soon as an exchange
    # box has focus.
    QsoErrorString = None

    # -- capabilities (the old hasattr() probes) ---------------------------
    UsesESM = True  # process_esm() drives the ESM state machine
    SupportsFT8 = False  # ft8_handler() accepts WSJT-X/FlDigi packets
    WritesEDI = False  # edi() writes a VHF/UHF EDI file
    WritesGridLocator = True  # the Cabrillo header has a GRID-LOCATOR line
    # What the Cabrillo LOCATION line says when the station has no ARRL
    # section; most contests leave it empty, CQ WW VHF writes "DX".
    LocationFallback = ""
    SendsRTCScore = False  # online_score_xml() feeds the real-time score page

    # -- scoring (UDC [Contest] names) --------------------------------------
    # The bands the contest is run on, in MHz.  UDC has no band list, so this
    # is a plain name; it documents the contest and lets a test reject a log
    # that strays off-band.
    Bands = ()
    # Which zone scheme the contest exchanges: "CQ" (most) or "IARU".  (UDC.)
    ZoneType = "CQ"
    # The .sec list a section multiplier is validated against (UDC's
    # MultWindowType): "Section", "DOK", or the name of a user file.
    MultWindowType = ""
    # Points for a valid contact: a number, or a rule list in N1MM's
    # PointsPerContact grammar.  A rule list is evaluated by points() against
    # the contact and the station; a contest whose points it cannot express
    # (a band matrix crossed with the operator's side, say) overrides points().
    PointsPerContact = 0
    # e.g. "40m, 1, 80m, 2, 160m, 3" or "MyCountry, 1, SameContinent, 2".
    PointsRules = ""
    # The multipliers, up to three, named and counted the way UDC does it:
    # MultiplierNName is the display name, MultSqlStringN the kind of key,
    # IsMultNPer how the key is counted (see MULT_PER_COLUMNS), NumMults how
    # many slots are in use.
    NumMults = 0
    Multiplier1Name = None
    MultSqlString = None
    IsMult1Per = None
    Multiplier2Name = None
    MultSqlString2 = None
    IsMult2Per = None
    Multiplier3Name = None
    MultSqlString3 = None
    IsMult3Per = None
    # The default "per" for a slot that does not name its own.
    IsMultPer = 4  # once per contest
    # UDC's per-slot multiplier rules.  MultMultN = 0 keeps the multiplier for
    # display but leaves it out of the score; DoNotCountMeAsMultN drops the
    # operator's own country/section/prefix; CountMultOnlyForN and
    # DoNotCountMultOnlyForN filter by country or continent;
    # CountMultOnlyForSecN filters by section; MultiplierBands limits the
    # bands a multiplier counts on (0 = no restriction).
    MultMult = 1
    MultMult2 = 1
    MultMult3 = 1
    DoNotCountMeAsMult = False
    DoNotCountMeAsMult2 = False
    DoNotCountMeAsMult3 = False
    CountMultOnlyFor = ()
    CountMultOnlyFor2 = ()
    CountMultOnlyFor3 = ()
    DoNotCountMultOnlyFor = ()
    DoNotCountMultOnlyFor2 = ()
    DoNotCountMultOnlyFor3 = ()
    CountMultOnlyForSec = ()
    CountMultOnlyForSec2 = ()
    CountMultOnlyForSec3 = ()
    MultiplierBands = 0

    parent = None  # the main window (or the contest harness)

    def __init__(self, parent):
        self.parent = parent
        # Parse once: the rules are a class constant, and points() runs for
        # every contact.
        self._points_rules = (
            points_rules.parse_points(self.PointsRules) if self.PointsRules else None
        )
        self._cabrillo_format = (
            cabrillostring.parse_cabrillostring(self.CabrilloString)
            if self.CabrilloString
            else None
        )
        if self.PeriodMinutes:
            self._current_period = self.current_period_key()

    # -- the names the application used before this was a class -------------
    @property
    def section_list(self):
        """The :attr:`MultWindowType` list, or None when none is named."""
        if not self.MultWindowType:
            return None
        return sections.load_sec(self.MultWindowType)

    @property
    def name(self):
        """The old name for :attr:`DisplayName`."""
        return self.DisplayName

    @property
    def cabrillo_name(self):
        """The old name for :attr:`CabrilloName`."""
        return self.CabrilloName

    @property
    def mode(self):
        """The old name for :attr:`Mode`."""
        return self.Mode

    @property
    def dupe_type(self):
        """The old name for :attr:`DupeType`."""
        return self.DupeType

    # -- what the scoring rules are allowed to see --------------------------
    @property
    def station_info(self):
        """The operator's own station: the row, with the country facts added.

        The main window builds this when the station is loaded or edited, so a
        rule that asks about our own continent or prefix does not repeat the
        country lookup.  A bare station row -- a test's fake main window, for
        example -- is completed once and kept for the life of the contest.
        """
        info = getattr(self.parent, "station_info", None)
        if info:
            return info
        station = getattr(self.parent, "station", {}) or {}
        cached = getattr(self, "_station_info", None)
        if cached is not None and cached[0] is station:
            return cached[1]
        info = contact_info.station_facts(self.cty_lookup, station)
        self._station_info = (station, info)
        return info

    @property
    def contest_settings(self):
        """The contest's setup, as the operator chose it."""
        return getattr(self.parent, "contest_settings", {}) or {}

    @property
    def database(self):
        """The log, for the few rules that ask it a question."""
        return getattr(self.parent, "database", None)

    @property
    def cty_lookup(self):
        """The country-file lookup, for the rules that need the raw entry."""
        return getattr(self.parent, "cty_lookup", None)

    @property
    def columns(self):
        """The old name for :attr:`LogInfo`."""
        return self.LogInfo

    # -- setup --------------------------------------------------------------
    def entry_boxes(self):
        """The boxes this contest wants, with their labels and visibility.

        The result is passed straight to ``Fields.configure()``.
        """
        boxes = parse_entry_window_info(self.EntryWindowInfo)
        labels = tuple(self.FrameText)
        accessible = tuple(self.AccessibleNames)
        described = []
        for index, box in enumerate(boxes):
            # An empty entry means "use the box's default label", so a .udc
            # without FrameText (or a short one) still labels every field.
            if index < len(labels) and labels[index]:
                box.label = labels[index]
            if index < len(accessible):
                box.accessible = accessible[index]
            described.append(box)
        return tuple(described)

    def declared_boxes(self) -> tuple:
        """``(name, column)`` for every box the contest declares, in order."""
        return tuple((box.spec.name, box.spec.column) for box in self.entry_boxes())

    def default_next_field_name(self) -> str:
        """The first box the operator still has to fill.

        Reports are skipped (the mode fills them) and so is the sent-exchange
        box (prefill fills it).  A contest that shows only reports falls back
        to the first box after the sent report -- DXpedition's received report
        -- and a window with no exchange boxes leaves the callsign alone.
        """
        boxes = self.declared_boxes()
        for name, column in boxes:
            if column not in ("SNT", "RCV", "SentNr"):
                return name
        for name, _ in boxes:
            if name != "SNTText":
                return name
        return "callsign"

    def default_esm_exchange_field_name(self) -> str:
        """The last box: the received exchange, whatever its name."""
        boxes = self.declared_boxes()
        if boxes:
            return boxes[-1][0]
        all_boxes = self.entry_boxes()
        return all_boxes[-1].spec.name if all_boxes else "callsign"

    def next_field_name(self) -> str:
        """Where a lookup leaves the focus: the declaration or the default."""
        return self.NextField or self.default_next_field_name()

    def esm_field_name(self) -> str:
        """The box that finishes the contact: the declaration or the last one."""
        return self.ESMExchangeField or self.default_esm_exchange_field_name()

    def init_contest(self, entry):
        """Set up the entry window and the SPACE cycle for this contest."""
        self.interface(entry)
        self.set_tab_next(entry)
        target = entry_edit(entry, self.next_field_name())
        if target is None:
            fields = getattr(entry, "fields", None)
            target = fields.last_edit() if fields is not None else entry.callsign
        entry.next_field = target

    def interface(self, entry):
        """Show the boxes this contest uses, and (re)label them.

        ``Fields.configure`` only rebuilds the widgets when the set of boxes
        changes, so a language switch or a contest switch that keeps the same
        row preserves what the operator typed.
        """
        fields = getattr(entry, "fields", None)
        if fields is None:
            return
        if fields.configure(self.entry_boxes()):
            after = getattr(entry, "after_fields_rebuilt", None)
            if after is not None:
                after()

    def visible_fields(self, entry) -> tuple:
        """The entry fields this contest shows, callsign first, in window order.

        The callsign is always shown; the rest are the contest's boxes, in the
        order it declared them.
        """
        fields = getattr(entry, "fields", None)
        if fields is not None and fields.all_names():
            return ("callsign",) + fields.names()
        return ("callsign",) + tuple(box.spec.name for box in self.entry_boxes())

    def set_tab_next(self, entry):
        """SPACE walks the entry fields in window order, then wraps.

        SPACE moves forward, so it does not wrap to the first field unless
        there is nothing after it.
        """
        order = entry.fields.display_order()
        entry.tab_next = {
            edit: order[(index + 1) % len(order)] for index, edit in enumerate(order)
        }

    # -- logging ------------------------------------------------------------
    def reset_label(self, entry):
        """Called after a field is cleared.  Only a few contests need this."""

    def report_default(self) -> str:
        """The RST a contest sends when its entry window has no report box.

        The old fixed window always had two report boxes, so a contest that
        hid them still had them filled by the mode switch.  A declared window
        has no box to read, so the value comes from the mode: phone is 59,
        everything else 599.
        """
        mode = getattr(self.parent, "current_mode", "")
        if not isinstance(mode, str):
            mode = ""
        if mode in ("LSB", "USB", "SSB", "FM", "AM"):
            return "59"
        if not mode and self.Mode == "SSB":
            return "59"
        return "599"

    def current_period_key(self, now=None) -> str:
        now = now or datetime.datetime.now(datetime.UTC)
        return period_key(
            now.strftime("%Y-%m-%d %H:%M:%S"),
            self.PeriodMinutes,
            self.PeriodAnchor,
        )

    def needs_refresh(self, now=None) -> bool:
        """Whether a periodic bandmap dupe refresh is due."""
        if self.RefreshDupesEveryMinute:
            return True
        if not self.PeriodMinutes:
            return False

        key = self.current_period_key(now)
        if self._current_period != key:
            if hasattr(self.parent, "statusbar"):
                self.parent.statusbar.showMessage(
                    f"Contest period changed: {key[-5:]}", 300_000
                )
            self._current_period = key
            return True
        return False

    def is_dupe(self, call: str, band, mode: str, contact=None, entry=None) -> bool:
        """Is this call on this band+mode a dupe?  (UDC DupeType)

        The question the log, the bandmap and the call field all ask.  A
        contest whose dupe rule UDC cannot express sets ``DupeType = 5`` and
        overrides :meth:`specific_contest_check_dupe`.
        """
        return dupe_result(
            self.parent.database,
            self.DupeType,
            call,
            band,
            normalize_mode(mode),
            self.specific_contest_check_dupe,
            contact=contact,
            entry=entry,
        )

    def contact_is_invalid(
        self, call: str, band, mode: str, fields, is_dupe: bool = False
    ) -> tuple[bool, str]:
        """Whether this contact is allowed, and why not.

        A separate question from :meth:`is_dupe`: a call may be workable but
        already logged, or new but invalid for this contest.  ``is_dupe`` is
        passed in so a rule that needs it does not repeat the query.
        """
        return False, ""

    def specific_contest_check_dupe(self, call: str, contact=None, entry=None) -> dict:
        """The DupeType-5 hook: a contest that dupe-checks its own way."""
        return {"isdupe": False}

    # -- what is known about a call -----------------------------------------
    def sent_serial(self, entry=None) -> str:
        """The next serial for the sent exchange, zero-padded to three digits."""
        serial = getattr(entry, "current_sn", None) if entry is not None else None
        serial = str(serial).zfill(3)
        if serial in ("None", "REQUESTED"):
            return "001"
        return serial

    def history_prefill(self, fields=None) -> dict[str, str]:
        """The complete call-history prefill map for the recalled *fields*."""
        return contact_info.history_prefill(
            fields or {}, getattr(self, "HistoryPrefill", None)
        )

    def history_line(self, history) -> str:
        """Format one CALLHISTORY row for the entry window's history label."""
        if not history:
            return ""
        template = getattr(self, "HistoryLine", "") or ""
        if not template:
            return ""
        if isinstance(template, (tuple, list)):
            template = ", ".join("{%s}" % name for name in template)
        values = {}
        for key, value in history.items():
            text = str(value).strip() if value not in (None, "") else ""
            if text and text != "0":
                values[key] = text
        parts = []
        for segment in str(template).split(","):
            rendered = segment.strip().format_map(defaultdict(str, values)).strip()
            if rendered:
                parts.append(rendered)
        return ", ".join(parts)

    def prefill_contact(
        self, call, band=None, mode=None, fields=None, entry=None
    ) -> dict[str, str]:
        """Return entry-box values to offer for *call*.

        Keys are contact columns (``SentNr``, ``SNT``, ``RCV``, ``NR``,
        ``Exchange1``, ...) or entry-box names (``Exchange1Text``,
        ``SectText``); a box name only fills that box and is not a contact
        column.  *fields* is the recalled contact row.  A contest returns the
        complete set of values it manages; an empty string clears a box.
        """
        settings = self.contest_settings
        setting = str(settings.get("SentExchange", "") or "")
        macro = setting or self.DefaultContestExchange
        if not macro:
            return {}
        process = getattr(entry, "process_macro", None)
        if not callable(process):
            return {}
        exchange = str(process(macro, cut=False) or "")
        return {"SentNr": exchange} if exchange else {}

    def contact_mults(self, contact, is_invalid: bool = False) -> tuple:
        """What each declared multiplier is worth for *contact*."""
        return tuple(
            contact_info.MultInfo(
                name=name or key,
                type=self.mult_type_name(slot),
                value=self.mult_value(slot, contact),
                is_new=not is_invalid and bool(self.is_new_mult(slot, contact)),
                per=per,
            )
            for slot, name, key, per in self._mult_slots()
        )

    def contact_info(self, call, band=None, mode=None, contact=None, entry=None):
        """Everything known about *call*: where it is, and what it is worth.

        The call field, the rotator and (later) the bandmap all ask this.  A
        bandmap spot passes only ``Call``/``Band``/``Mode``; a call-derived
        multiplier still answers, an exchange-derived one cannot until the
        exchange has been typed.
        """
        return contact_info.build(
            self.parent, self, call, band, mode, contact, entry=entry
        )

    def points(self, contact):
        """Points for a logged *contact*.

        A dupe is not scored: the caller answers that question and does not
        ask for points when the contact is one, so a contact that scores is
        not a dupe.  Otherwise :attr:`PointsRules` decides, or else
        :attr:`PointsPerContact`.  A contest whose points the rule grammar
        cannot express (WPX's North-America asymmetry, WAG's DL side)
        overrides this.
        """
        if self._points_rules is not None:
            return points_rules.score(
                self._points_rules,
                contact=contact or {},
                station=self.station_info,
                lookup=self.cty_lookup,
                sent_exchange=str(self.contest_settings.get("SentExchange", "") or ""),
            )
        return self.PointsPerContact

    def set_contact_vars(self, contact, entry):
        """Copy each declared box into the contact column it names.

        The base mapping is the N1MM one (SNTText -> SNT, RcvNrText -> NR, …);
        a contest whose exchange is parsed, normalised or derived overrides
        this.  A window without report boxes gets the mode's default reports.
        Multipliers are marked after the columns are filled.
        """
        columns = set()
        for box in self.entry_boxes():
            edit = getattr(entry.fields, box.spec.name, None)
            if edit is None or not box.spec.column:
                continue
            contact[box.spec.column] = edit.text()
            columns.add(box.spec.column)
        if "SNT" not in columns:
            contact["SNT"] = self.report_default()
        if "RCV" not in columns:
            contact["RCV"] = self.report_default()

    # -- multipliers --------------------------------------------------------
    def _mult_slots(self):
        """``(slot, name, key, per)`` for each declared multiplier."""
        declared = (
            (1, self.Multiplier1Name, self.MultSqlString, self.IsMult1Per),
            (2, self.Multiplier2Name, self.MultSqlString2, self.IsMult2Per),
            (3, self.Multiplier3Name, self.MultSqlString3, self.IsMult3Per),
        )
        for slot, name, key, per in declared:
            if slot > self.NumMults or key is None:
                continue
            if per is None:
                per = self.IsMultPer
            yield slot, name, key, MULT_PER_COLUMNS.get(per, ())

    def multiplier_slots(self):
        """The declared multiplier slots as ``(slot, name, key, per)``."""
        return tuple(
            (slot, name or key or f"Multiplier {slot}", key, per)
            for slot, name, key, per in self._mult_slots()
        )

    def all_mults(self, slot: int):
        """The possible values for *slot*, or None if they are open-ended."""
        return self.all_mults_for_key(self._mult_key(slot) or "")

    def all_mults_for_key(self, key: str):
        """The possible values for a multiplier key, or None if open-ended.

        LASTLETTER does not list numbers as these are rare to get by on the
        bands. When working stations like SP0A/8, the numbers still show up in
        the multiplier window.
        """
        if key == "LASTLETTER":
            return tuple("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
        if key == "CQZONE":
            return tuple(str(zone) for zone in range(1, 41))
        if key == "IARUZONE":
            return tuple(str(zone) for zone in range(1, 91))
        if key == "CountryPrefix":
            return _cty_country_prefixes()
        if key in ("Section", "Sect"):
            section_list = self.section_list
            if section_list is None:
                return None
            return _sorted_mult_values(section_list.codes)
        return None

    def worked_mults(self, slot: int):
        """The multiplier values currently present in the log for *slot*."""
        expression = self.mult_sql(slot)
        if expression is None:
            return ()
        rows = self.parent.database.fetch_mult_values(expression)
        return _sorted_mult_values(row["value"] for row in rows)

    def _mult_key(self, slot: int):
        """The declared ``MultSqlString`` for a slot."""
        return {
            1: self.MultSqlString,
            2: self.MultSqlString2,
            3: self.MultSqlString3,
        }.get(slot)

    def _mult_columns(self, slot: int) -> tuple:
        """The columns a slot's key is counted per."""
        for candidate, _, _, per in self._mult_slots():
            if candidate == slot:
                return per
        return ()

    def _slot_attr(self, slot: int, base: str):
        """A per-slot attribute: ``MultMult`` for 1, ``MultMult2`` for 2, ..."""
        name = base if slot == 1 else f"{base}{slot}"
        return getattr(self, name, getattr(self, base))

    def _mult_scored(self, slot: int) -> bool:
        """Whether a slot's count belongs to the score (UDC's MultMultN)."""
        return bool(self._slot_attr(slot, "MultMult"))

    def _lookup_entity(self, call: str) -> dict:
        lookup = getattr(self.parent, "cty_lookup", None)
        if lookup is None or not call:
            return {}
        try:
            result = lookup(call)
        except Exception:  # noqa: BLE001 -- a lookup must not break scoring
            return {}
        if not result:
            return {}
        return result.get(next(iter(result))) or {}

    def _contact_country(self, contact) -> str:
        text = str(contact.get("CountryPrefix") or "").upper()
        if text:
            return text
        return str(
            self._lookup_entity(contact.get("Call", "")).get("primary_pfx", "")
        ).upper()

    def _contact_continent(self, contact) -> str:
        text = str(contact.get("Continent") or "").upper()
        if text:
            return text
        return str(
            self._lookup_entity(contact.get("Call", "")).get("continent", "")
        ).upper()

    def _my_country(self) -> str:
        station = getattr(self.parent, "station", {}) or {}
        return str(
            self._lookup_entity(station.get("Call", "")).get("primary_pfx", "")
            or station.get("CountryPrefix", "")
        ).upper()

    def _my_section(self) -> str:
        station = getattr(self.parent, "station", {}) or {}
        return str(station.get("ARRLSection", "") or "").upper()

    def _my_wpx(self) -> str:
        station = getattr(self.parent, "station", {}) or {}
        return calculate_wpx_prefix(station.get("Call", "")).upper()

    def _country_condition(self, tokens) -> str | None:
        prefixes, continents = _split_mult_values(tokens)
        parts = []
        if prefixes:
            parts.append(f"upper(CountryPrefix) IN ({_sql_values(prefixes)})")
        if continents:
            parts.append(f"upper(Continent) IN ({_sql_values(continents)})")
        return f"({' OR '.join(parts)})" if parts else None

    def _mult_allowed(self, slot: int, contact, value) -> bool:
        """Apply UDC's multiplier filters to one contact's key."""
        bands = MULTIPLIER_BANDS.get(self.MultiplierBands)
        if bands:
            band = band_mhz_of(contact.get("Band"))
            if band and not any(abs(band - item) < 0.01 for item in bands):
                return False

        tokens = self._slot_attr(slot, "CountMultOnlyFor")
        prefixes, continents = _split_mult_values(tokens)
        if prefixes or continents:
            country = self._contact_country(contact)
            continent = self._contact_continent(contact)
            if not (
                (prefixes and country in prefixes)
                or (continents and continent in continents)
            ):
                return False

        tokens = self._slot_attr(slot, "DoNotCountMultOnlyFor")
        prefixes, continents = _split_mult_values(tokens)
        if prefixes or continents:
            country = self._contact_country(contact)
            continent = self._contact_continent(contact)
            if (prefixes and country in prefixes) or (
                continents and continent in continents
            ):
                return False

        sections = self._slot_attr(slot, "CountMultOnlyForSec")
        if sections and str(contact.get("Sect", "")).upper() not in sections:
            return False

        if self._slot_attr(slot, "DoNotCountMeAsMult"):
            key = self._mult_key(slot) or ""
            text = str(value).upper()
            if key in ("Section", "Sect") and text == self._my_section():
                return False
            if key == "CountryPrefix" and text == self._my_country():
                return False
            if key == "WPXPrefix" and text == self._my_wpx():
                return False
        return True

    def _mult_sql_conditions(self, slot: int) -> list:
        """The SQL filters for a slot's multiplier key."""
        conditions = []
        bands = MULTIPLIER_BANDS.get(self.MultiplierBands)
        if bands:
            conditions.append(f"Band IN ({_sql_values(bands)})")

        tokens = self._slot_attr(slot, "CountMultOnlyFor")
        if tokens:
            condition = self._country_condition(tokens)
            if condition:
                conditions.append(condition)

        tokens = self._slot_attr(slot, "DoNotCountMultOnlyFor")
        if tokens:
            condition = self._country_condition(tokens)
            if condition:
                conditions.append(f"NOT {condition}")

        sections = self._slot_attr(slot, "CountMultOnlyForSec")
        if sections:
            conditions.append(f"upper(Sect) IN ({_sql_values(sections)})")

        if self._slot_attr(slot, "DoNotCountMeAsMult"):
            key = self._mult_key(slot) or ""
            mine = ""
            column = ""
            if key in ("Section", "Sect"):
                mine, column = self._my_section(), "Sect"
            elif key == "CountryPrefix":
                mine, column = self._my_country(), "CountryPrefix"
            elif key == "WPXPrefix":
                mine, column = self._my_wpx(), "WPXPrefix"
            if mine and column:
                conditions.append(
                    f"upper({column}) != '{mine.replace(chr(39), chr(39) * 2)}'"
                )
        return conditions

    def mult_type_name(self, slot: int) -> str:
        """The score-page id for a slot's multiplier (see RTC_MULT_TYPES)."""
        key = self._mult_key(slot) or ""
        return RTC_MULT_TYPES.get(key, key.lower())

    def mult_sql_for_key(self, key: str):
        """The unfiltered SQL expression for a multiplier key, or None."""
        entry = MULT_KEYS.get(key or "")
        return entry[0] if entry else None

    def mult_sql(self, slot: int):
        """The SQL expression for a slot's key, or None if it has no name.

        UDC's filters (count only for, bands, own country, ...) are part of the
        expression, so counting the log and marking a contact agree.
        """
        base = self.mult_sql_for_key(self._mult_key(slot) or "")
        if base is None:
            return None
        conditions = self._mult_sql_conditions(slot)
        if conditions:
            return f"CASE WHEN {' AND '.join(conditions)} THEN ({base}) END"
        return base

    def mult_value(self, slot: int, contact):
        """The multiplier a contact contributes to a slot, or None.

        Works on a logged contact, on the one being typed, and on a bandmap
        spot (which carries only Call/Band/Mode); a key that needs the received
        exchange returns None until it has been entered.  The slot's filters
        (UDC's CountMultOnlyFor, DoNotCountMeAsMult, ...) are applied here too.
        """
        entry = MULT_KEYS.get(self._mult_key(slot) or "")
        if not entry:
            return None
        value = entry[1](contact)
        if not self._mult_allowed(slot, contact, value):
            return None
        return value

    def is_new_mult(self, slot: int, contact) -> int:
        """1 when the contact's key for this slot is not in the log yet."""
        value = self.mult_value(slot, contact)
        expression = self.mult_sql(slot)
        if not value or expression is None:
            return 0
        result = self.parent.database.mult_key_exists(
            expression,
            value,
            self._mult_columns(slot),
            band=contact.get("Band"),
            mode=contact.get("Mode"),
        )
        return 0 if result.get("count", 0) else 1

    def mark_multipliers(self, contact, info):
        """Apply the computed points and IsMultiplierN flags to *contact*."""
        contact_info.apply(contact, info)

    def sent_exchange(self, contact=None) -> str:
        """The fixed sent-exchange text from the contest setup."""
        return str(self.contest_settings.get("SentExchange", "") or "").upper()

    def fill_fixed_sent_exchange(self, contact, entry) -> None:
        """Fill SentNr from SentExchange when the window has no SentNr box."""
        if getattr(entry.fields, "SntNrText", None) is not None:
            return
        if contact.get("SentNr") in (None, "", 0):
            contact["SentNr"] = self.sent_exchange(contact)

    def prepare_contact(self, contact, entry):
        """Hook for contest-specific preparation before ContactInfo is built."""

    def before_log_contact(self, contact, entry):
        """Hook for contest-specific checks before a contact is logged."""

    def after_log_contact(self, contact, entry):
        """Hook for contest-specific work after a contact is logged."""

    # -- the score display --------------------------------------------------
    def show_qso(self):
        """Number of QSOs in the log."""
        result = self.parent.database.fetch_qso_count()
        if result:
            return int(result.get("qsos", 0))
        return 0

    def _mult_count(self, slot: int) -> int:
        """How many distinct values of a slot's key the log holds."""
        expression = self.mult_sql(slot)
        if expression is None:
            return 0
        result = self.parent.database.fetch_mult_key_count(
            expression, self._mult_columns(slot)
        )
        return int(result.get("count", 0)) if result else 0

    def show_mults(self):
        """Multiplier count for the score display; 0 when there are none."""
        return sum(
            self._mult_count(slot)
            for slot, _, _, _ in self._mult_slots()
            if self._mult_scored(slot)
        )

    def calc_score(self):
        """Claimed score: the points, times the multipliers if there are any."""
        result = self.parent.database.fetch_points()
        points = 0
        if result is not None:
            points = int(result.get("Points") or 0)
        if any(self._mult_scored(slot) for slot, _, _, _ in self._mult_slots()):
            return points * self.show_mults()
        return points

    def recalculate_mults(self):
        """Mark the first contact of each multiplier in the log.

        Replayed in time order: a key already seen on the same band and/or mode
        (per the declaration) is not a multiplier again.  A contest whose key
        cannot be expressed in SQL (WAG's district) still works, because the
        marking goes through :meth:`mult_value`.
        """
        slots = list(self._mult_slots())
        if not slots:
            return
        seen = {slot: set() for slot, _, _, _ in slots}
        for contact in self.parent.database.fetch_all_contacts_asc():
            for slot, _, _, per in slots:
                value = self.mult_value(slot, contact)
                key = (value,) + tuple(contact.get(column, "") for column in per)
                if value in (None, "") or key in seen[slot]:
                    contact[f"IsMultiplier{slot}"] = 0
                    continue
                seen[slot].add(key)
                contact[f"IsMultiplier{slot}"] = 1
            self.parent.database.change_contact(contact)
        self.after_recalculate_mults()

    def after_recalculate_mults(self):
        """Hook for a contest that has to poke the UI after a rescore."""

    # -- the score page / cluster -------------------------------------------
    def get_mults(self):
        """Multiplier counts for the real-time score XML, keyed by type id."""
        slots = [entry for entry in self._mult_slots() if self._mult_scored(entry[0])]
        if not slots:
            return {}
        if len(slots) == 1:
            return {self.mult_type_name(slots[0][0]): self._mult_count(slots[0][0])}
        return {
            self.mult_type_name(slot): self._mult_count(slot) for slot, _, _, _ in slots
        }

    def just_points(self):
        """Raw points before multipliers, for the real-time score XML."""
        return get_points(self.parent)

    def online_score_xml(self):
        """The XML the real-time score page wants.

        Set :attr:`SendsRTCScore` for the contests that used to import this
        from :mod:`not1mm.lib.plugin_common`; the application asks for it by
        that flag, not by looking for the method.
        """
        return plugin_common.online_score_xml(self.parent)

    # -- the FT8/digital handler -------------------------------------------
    def set_self(self):
        """Hand the main window to the plugin.  The base already has it."""

    # -- export -------------------------------------------------------------
    def adif(self):
        """Export the log as ADIF.

        ADIF's ``CONTEST_ID`` is the Cabrillo name, unless the contest overrides
        :attr:`ADIFContestID`.
        """
        gen_adif(
            self.parent,
            self.CabrilloName,
            self.ADIFContestID or self.CabrilloName,
        )

    def cabrillo(self, filename, file_encoding):
        """Write the Cabrillo file, one :meth:`cabrillo_qso_line` per QSO.

        The file to write is the caller's business: the export asks for it with
        a save dialog and hands the answer here, see
        :func:`not1mm.lib.plugin_common.generate_cabrillo`.
        """
        parent = self.parent
        logger.debug("******Cabrillo*****")
        logger.debug("Station: %s", f"{parent.station}")
        logger.debug("Contest: %s", f"{parent.contest_settings}")
        logger.debug("%s", filename)
        log = parent.database.fetch_all_contacts_asc()
        try:
            with open(
                filename, "w", encoding=file_encoding, newline=""
            ) as file_descriptor:
                self._cabrillo_header(file_descriptor, file_encoding)
                for contact in log:
                    for qso_line in self.cabrillo_qso_lines(contact):
                        output_cabrillo_line(
                            qso_line,
                            "\r\n",
                            file_descriptor,
                            file_encoding,
                        )
                output_cabrillo_line(
                    "END-OF-LOG:", "\r\n", file_descriptor, file_encoding
                )
            parent.show_message_box(f"Cabrillo saved to: {filename}")
        except OSError as exception:
            logger.critical(
                "cabrillo: IO error: %s, writing to %s", exception, filename
            )
            parent.show_message_box(f"Error saving Cabrillo: {exception} {filename}")
            return

    def _cabrillo_header(self, file_descriptor, file_encoding):
        """Write everything before the first QSO line.

        The station and category lines are the same for every contest; only
        the handful of contests that omit or reorder them write their own
        :meth:`cabrillo`.
        """
        parent = self.parent
        station = parent.station
        settings = parent.contest_settings

        def line(text):
            output_cabrillo_line(text, "\r\n", file_descriptor, file_encoding)

        line("START-OF-LOG: 3.0")
        line(f"CREATED-BY: Not1MM v{version.__version__}")
        line(f"CONTEST: {self.cabrillo_contest_name()}")
        if station.get("Club", ""):
            line(f"CLUB: {station.get('Club', '').upper()}")
        line(f"CALLSIGN: {station.get('Call', '')}")
        line(f"LOCATION: {self.cabrillo_location()}")
        line(f"CATEGORY-OPERATOR: {settings.get('OperatorCategory', '')}")
        line(f"CATEGORY-ASSISTED: {settings.get('AssistedCategory', '')}")
        line(f"CATEGORY-BAND: {settings.get('BandCategory', '')}")
        line(f"CATEGORY-MODE: {self.cabrillo_category_mode()}")
        line(f"CATEGORY-TRANSMITTER: {settings.get('TransmitterCategory', '')}")
        if settings.get("OverlayCategory", "") != "N/A":
            line(f"CATEGORY-OVERLAY: {settings.get('OverlayCategory', '')}")
        if self.WritesGridLocator:
            line(f"GRID-LOCATOR: {station.get('GridSquare', '')}")
        line(f"CATEGORY-POWER: {settings.get('PowerCategory', '')}")
        line(f"CLAIMED-SCORE: {self.calc_score()}")
        ops = ""
        for op in parent.database.get_ops():
            ops += f"{op.get('Operator', '')}, "
        if station.get("Call", "") not in ops:
            ops += f"@{station.get('Call', '')}"
        else:
            ops = ops.rstrip(", ")
        line(f"OPERATORS: {ops}")
        line(f"NAME: {station.get('Name', '')}")
        line(f"ADDRESS: {station.get('Street1', '')}")
        line(f"ADDRESS-CITY: {station.get('City', '')}")
        line(f"ADDRESS-STATE-PROVINCE: {station.get('State', '')}")
        line(f"ADDRESS-POSTALCODE: {station.get('Zip', '')}")
        line(f"ADDRESS-COUNTRY: {station.get('Country', '')}")
        line(f"EMAIL: {station.get('Email', '')}")
        soapboxlines = self.parent.contest_settings.get("Soapbox", "").splitlines()
        for sbline in soapboxlines:
            line(f"SOAPBOX: {sbline}")

    def cabrillo_contest_name(self) -> str:
        """The ``CONTEST:`` value: the Cabrillo name, unless this contest differs.

        CQ WW VHF is the one contest whose Cabrillo name follows the setup's
        mode category (``CQ-VHF-DIGI`` for the digital weekend), so it is a
        method rather than the constant :attr:`CabrilloName` -- which stays the
        contest's identity either way.
        """
        return self.CabrilloName

    def cabrillo_location(self) -> str:
        """The ``LOCATION:`` value: the station's ARRL section, or the fallback.

        A contest that derives it from something else overrides: the NA Sprint
        sends its location as part of the exchange, so the location it sent is
        what the header carries.
        """
        return self.parent.station.get("ARRLSection", "") or self.LocationFallback

    def cabrillo_category_mode(self) -> str:
        """The ``CATEGORY-MODE`` value, from the contest setup.

        Cabrillo wants ``MIXED`` where the setup records a combination; a
        contest whose sponsor spells digital or RTTY another way overrides.
        """
        mode = self.parent.contest_settings.get("ModeCategory", "")
        if mode in ("SSB+CW", "SSB+CW+FM", "SSB+CW+DIGITAL", "BOTH"):
            return "MIXED"
        return mode

    def cabrillo_mode(self, mode: str) -> str:
        """The Cabrillo mode code for an ADIF mode.

        Cabrillo knows five -- CW, PH, FM, RY and DG
        (https://wwrof.org/cabrillo/cabrillo-qso-data/) -- so RTTY is written
        ``RY`` and never ``RTTY``.  FM is normally phone; a VHF/UHF sponsor
        that scores it as its own mode overrides this.  The PSK sub-codes are
        a sponsor's, not Cabrillo's: the Russian WW PSK Contest asks for
        BPSK31/BPSK63/BPSK125 as ``PS``/``PM``/``PO``
        (https://www.rdrclub.ru/index.php/russian-ww-psk-contest/49-rus-ww-psk-rules).
        RSGB counts them differently -- PSK63 is ``PS`` there
        (https://www.rsgbcc.org/hf/rules/2025/rautumn.shtml) -- so a contest
        that follows another sponsor overrides this method.
        """
        return default_cabrillo_mode(mode)

    def cabrillo_qso_lines(self, contact):
        """The ``QSO:`` lines for one contact.

        Almost every contest writes one line per contact.  A contest that
        expands a county line -- "ORAN/SBER" -- into one line per county pair
        returns several, so the writer asks for the lines rather than the line.
        """
        return [self.cabrillo_qso_line(contact)]

    def cabrillo_qso_line(self, contact):
        """One ``QSO:`` line of the Cabrillo file.

        The default is the exchange layout almost every contest uses: RST and
        a serial number, sent and received.  A contest that sends a name, a
        grid, a section or something else overrides this.
        """
        if self._cabrillo_format is not None:
            parent = self.parent
            settings = getattr(parent, "contest_settings", {}) or {}
            sent = str(contact.get("SentNr", "")) or str(
                settings.get("SentExchange", "") or ""
            )
            return cabrillostring.qso_line(
                self._cabrillo_format,
                contact,
                my_call=str(contact.get("StationPrefix", "")),
                mode=self.cabrillo_mode(contact.get("Mode", "")),
                sent_exchange=sent,
            )

        the_date_and_time = contact.get("TS", "")
        loggeddate = the_date_and_time[:10]
        loggedtime = the_date_and_time[11:13] + the_date_and_time[14:16]
        frequency = str(round(contact.get("Freq", "0"))).rjust(5)
        # A UDC records its exchange in the last declared box; a plugin uses
        # the serial columns.
        sent_column = getattr(self, "UdcSentColumn", "SentNr") or "SentNr"
        received_column = getattr(self, "UdcReceivedColumn", "NR") or "NR"
        return (
            f"QSO: {frequency} {self.cabrillo_mode(contact.get('Mode', ''))} "
            f"{loggeddate} {loggedtime} "
            f"{contact.get('StationPrefix', '').ljust(13)} "
            f"{str(contact.get('SNT', '')).ljust(3)} "
            f"{str(contact.get(sent_column, '')).ljust(6)} "
            f"{contact.get('Call', '').ljust(13)} "
            f"{str(contact.get('RCV', '')).ljust(3)} "
            f"{str(contact.get(received_column, '')).ljust(6)}"
        )

    # -- ESM ----------------------------------------------------------------
    def qso_error_rules(self) -> tuple:
        """The QsoErrorString rules that decide whether the exchange is here."""
        return parse_qso_error_string(self.QsoErrorString, self.esm_field_name())

    def esm_exchange_edits(self, entry) -> tuple:
        """The line edits ESM acts on when the operator is in the exchange.

        The boxes named in ``QsoErrorString`` when it is declared; with ``""``
        every non-report box, because there is nothing to check and any
        exchange field may finish the contact; with ``None`` the old single
        ``ESMExchangeField``.
        """
        if self.QsoErrorString is None:
            edit = entry_edit(entry, self.esm_field_name())
            return (edit,) if edit is not None else ()
        rules = self.qso_error_rules()
        if not rules:
            return tuple(
                field.edit
                for field in getattr(entry, "fields", ())
                if field.spec.column not in ("SNT", "RCV")
            )
        edits = []
        for rule in rules:
            edit = entry_edit(entry, rule.box)
            if edit is None:
                logger.warning(
                    "%s: QsoErrorString names %r, which is not declared",
                    self.DisplayName,
                    rule.box,
                )
                continue
            edits.append(edit)
        return tuple(edits)

    def esm_exchange_ready(self, entry) -> bool:
        """Do the QsoErrorString rules accept what is in the boxes?

        A hook as much as a check: a contest whose completeness depends on the
        station (NAQP's name + optional location, ARRL 160's DX/W-VE split) or
        on the shape of the text overrides this, and keeps the base's response
        -- AGN when it is not ready, the exchange/QRZ and LOGIT when it is.
        """
        for rule in self.qso_error_rules():
            edit = entry_edit(entry, rule.box)
            if edit is None:
                continue
            if not rule.accepts(edit.text()):
                return False
        return True

    def process_esm(self, entry, new_focused_widget=None, with_enter=False):
        """Drive the Enter-Sends-Message state machine for this contact.

        The exchange counts as copied when the contest's QsoErrorString rules
        accept it; otherwise ESM asks for a repeat.  That is deliberately not
        a validity check: an exchange our rules do not recognise is not fixed
        by a repeat, so judging it (and letting the operator log anyway) is a
        separate concern.  A contest whose macros go somewhere other than the
        function keys overrides this, as the RTTY contests do.
        """
        parent = self.parent
        if new_focused_widget is not None:
            entry.current_widget_object = new_focused_widget
        focused = getattr(entry, "current_widget_object", None)

        for a_button in entry.fkey_widgets.values():
            entry.restore_button_color(a_button)

        exchange_edits = self.esm_exchange_edits(entry)
        buttons_to_send = []
        if parent.pref.get("run_state"):
            if focused is entry.callsign:
                if len(entry.callsign.text()) < 3:
                    entry.make_button_green(entry.esm_dict["CQ"])
                    buttons_to_send.append(entry.esm_dict["CQ"])
                    entry.esm_call_sent = ""
                elif len(entry.callsign.text()) > 2:
                    entry.make_button_green(entry.esm_dict["HISCALL"])
                    entry.make_button_green(entry.esm_dict["EXCH"])
                    buttons_to_send.append(entry.esm_dict["HISCALL"])
                    buttons_to_send.append(entry.esm_dict["EXCH"])

            elif any(focused is edit for edit in exchange_edits):
                if not self.esm_exchange_ready(entry):
                    entry.make_button_green(entry.esm_dict["AGN"])
                    buttons_to_send.append(entry.esm_dict["AGN"])
                else:
                    # If the operator corrected a busted callsign after the
                    # exchange was already sent, resend the corrected call
                    # ahead of the QRZ/TU macro so the other station logs the
                    # right callsign before the QSO is wiped.
                    self._resend_corrected_call(entry, buttons_to_send)
                    entry.make_button_green(entry.esm_dict["QRZ"])
                    buttons_to_send.append(entry.esm_dict["QRZ"])
                    buttons_to_send.append("LOGIT")

            if with_enter is True and bool(len(buttons_to_send)):
                for button in buttons_to_send:
                    if button:
                        if button == "LOGIT":
                            entry.save_contact()
                            entry.esm_call_sent = ""
                            continue
                        if button == entry.esm_dict.get("HISCALL"):
                            entry.esm_call_sent = entry.callsign.text()
                        entry.process_function_key(button)
        else:
            if focused is entry.callsign:
                if len(entry.callsign.text()) > 2:
                    entry.make_button_green(entry.esm_dict["MYCALL"])
                    buttons_to_send.append(entry.esm_dict["MYCALL"])

            elif any(focused is edit for edit in exchange_edits):
                if not self.esm_exchange_ready(entry):
                    entry.make_button_green(entry.esm_dict["AGN"])
                    buttons_to_send.append(entry.esm_dict["AGN"])
                else:
                    entry.make_button_green(entry.esm_dict["EXCH"])
                    buttons_to_send.append(entry.esm_dict["EXCH"])
                    buttons_to_send.append("LOGIT")

            if with_enter is True and bool(len(buttons_to_send)):
                for button in buttons_to_send:
                    if button:
                        if button == "LOGIT":
                            entry.save_contact()
                            continue
                        entry.process_function_key(button)

    def _resend_corrected_call(self, entry, buttons_to_send):
        """Queue HISCALL again when the callsign was fixed after the exchange."""
        parent = self.parent
        if (
            parent.pref.get("esm_send_corrected_call")
            and entry.esm_call_sent
            and entry.callsign.text() != entry.esm_call_sent
        ):
            entry.make_button_green(entry.esm_dict["HISCALL"])
            buttons_to_send.append(entry.esm_dict["HISCALL"])


def _import_optional(dotted_name: str):
    """Import *dotted_name*, or None if there is no such module.

    A ModuleNotFoundError raised from *inside* a module is not swallowed --
    only the lookup of the module itself counts.
    """
    try:
        return importlib.import_module(dotted_name)
    except ModuleNotFoundError as exc:
        if exc.name != dotted_name:
            raise
        return None


def _import_plugin(basename: str):
    """The plugin module a contest is defined in, by the name of its file.

    A contest is ``not1mm/plugins/<basename>.py``; ``<basename>`` is its
    identifier.  The class is stamped with it here, because this is the one
    place that knows the file name rather than the class's Cabrillo name.
    """
    module = _import_optional(f"not1mm.plugins.{basename}")
    if module is not None:
        contest_class = getattr(module, "Contest", None)
        if contest_class is not None:
            contest_class.BaseName = basename
    return module


# A basename that could be imported as a module; anything with a dot or a
# space in it (most Cabrillo names) is not worth trying.
_BASENAME = re.compile(r"[A-Za-z0-9_-]+")


@dataclass(frozen=True)
class ContestInfo:
    """One contest this installation can open."""

    basename: str  # where it is defined, and what the database stores
    display_name: str  # what to show, e.g. "CQ WPX CW"
    cabrillo_name: str = ""  # the Cabrillo CONTEST: value, e.g. "CQ-WPX-CW"
    sort_order: int = 100  # where it goes in the picker
    udc_path: Path | None = None  # set for a UDC-defined contest, None for a plugin

    @property
    def picker_label(self) -> str:
        """How the picker names the contest, Cabrillo name and all."""
        return contest_picker_label(self.display_name, self.cabrillo_name)


# A stored contest name that no longer resolves opens as this contest, so its
# contacts stay reachable until the operator picks the real one again.
FALLBACK_BASENAME = "general_logging"

_AVAILABLE: list[ContestInfo] | None = None


def _contest_info(basename: str) -> ContestInfo | None:
    """Read one plugin, or None if it declares no contest."""
    module = _import_plugin(basename)
    if module is None:
        return None
    metadata = getattr(module, "Contest", None)
    if metadata is None:
        logger.warning("Contest %s defines no Contest class", basename)
        return None
    if not getattr(metadata, "CabrilloName", None):
        logger.warning("Contest %s declares no Cabrillo name", basename)
        return None
    return ContestInfo(
        basename=basename,
        display_name=getattr(metadata, "DisplayName", None) or "",
        cabrillo_name=getattr(metadata, "CabrilloName", None) or "",
        sort_order=getattr(metadata, "SortOrder", 100),
    )


def _udc_info(path: Path) -> ContestInfo | None:
    """Read one .udc file, or None if it declares no contest."""
    from not1mm.lib.parse_udc import contest_from_udc, parse_udc

    udc = parse_udc(path)
    contest_class = contest_from_udc(udc)
    return ContestInfo(
        basename=udc.basename,
        display_name=getattr(contest_class, "DisplayName", None) or "",
        cabrillo_name=getattr(contest_class, "CabrilloName", None) or "",
        sort_order=getattr(contest_class, "SortOrder", 100),
        udc_path=path,
    )


def _scan_udcs(*, tolerant: bool = False) -> list[ContestInfo]:
    """Every UDC the installation can read, in file-name order."""
    from not1mm.lib.parse_udc import UdcError, udc_files

    found = []
    for _basename, path in sorted(
        udc_files().items(), key=lambda item: item[0].casefold()
    ):
        try:
            info = _udc_info(path)
        except UdcError as exc:
            if not tolerant:
                raise
            logger.warning("Skipping UDC %s: %s", path.name, exc)
            continue
        except Exception:  # noqa: BLE001 -- one broken file must not hide the rest
            if not tolerant:
                raise
            logger.warning(
                "Skipping UDC %s: it does not load", path.name, exc_info=True
            )
            continue
        if info is not None:
            found.append(info)
    return found


def _scan_contests(*, tolerant: bool = False) -> list[ContestInfo]:
    """Every contest definition: the plugins, then the UDC files.

    A definition that does not load is a hard error unless *tolerant*, in which
    case it is skipped with a warning and the rest are still offered.
    """
    found = []
    for basename in _contest_basenames():
        try:
            info = _contest_info(basename)
        except Exception:  # noqa: BLE001 -- one broken plugin must not hide the rest
            if not tolerant:
                raise
            logger.warning(
                "Skipping contest %s: it does not load", basename, exc_info=True
            )
            continue
        if info is not None:
            found.append(info)
    found.extend(_scan_udcs(tolerant=tolerant))
    return found


def available_contests() -> list[ContestInfo]:
    """Every contest this installation can open: the plugins and the UDCs.

    Built on demand, because it has to import each definition to read what it
    declares -- cheap once, and only needed when a contest has to be found by
    something other than the name of the file it lives in.  A broken definition
    is skipped rather than taking the registry down: a user-supplied .udc must
    not be able to hide every built-in contest.
    """
    global _AVAILABLE
    if _AVAILABLE is not None:
        return _AVAILABLE
    _AVAILABLE = _scan_contests(tolerant=True)
    return _AVAILABLE


def _contest_basenames() -> list[str]:
    """The name of every contest definition that ships with not1mm."""
    return sorted(
        path.stem for path in PLUGIN_PATH.glob("*.py") if path.stem != "__init__"
    )


def _find_module(basename: str):
    """The plugin module for *basename*.

    A basename is a plain import; a differently-cased one is matched against
    the plugin files.  A display or Cabrillo name is not an identifier and does
    not resolve here -- :func:`contest_basename_for_display` is the one place
    that turns a human label into a basename.
    """
    if not isinstance(basename, str) or not basename:
        return None
    if _BASENAME.fullmatch(basename):
        module = _import_plugin(basename)
        if module is not None:
            return module

    wanted = basename.casefold()
    for name in _contest_basenames():
        if name.casefold() == wanted:
            return _import_plugin(name)
    return None


def _find_udc(basename: str) -> Path | None:
    """The .udc file for *basename*.

    The file stem is the identifier; the match is case-insensitive.
    """
    from not1mm.lib.parse_udc import udc_files

    if not isinstance(basename, str) or not basename:
        return None
    wanted = basename.casefold()
    for stem, path in udc_files().items():
        if stem.casefold() == wanted:
            return path
    return None


def load_contest(basename: str, parent):
    """Open the contest called *basename* and bind it to the main window.

    A contest is a ``class Contest(ContestBase)`` in
    ``not1mm.plugins.<basename>`` (with test fixtures in
    ``not1mm/contest/<basename>/``), or a ``.udc`` file, whose stem is the
    identifier.
    """
    contest_class = contest_metadata(basename)
    if contest_class is None:
        raise ModuleNotFoundError(f"no contest named {basename!r}")
    return contest_class(parent)


def contest_metadata(basename: str):
    """The ``Contest`` class for *basename*, or None if there is no such contest.

    A plugin wins over a UDC file that claims the same basename, because the
    built-in contests are the ones the rest of the application is tested
    against.
    """
    module = _find_module(basename)
    if module is not None:
        contest_class = getattr(module, "Contest", None)
        if contest_class is None:
            logger.warning("Contest %s defines no Contest class", basename)
        return contest_class

    path = _find_udc(basename)
    if path is None:
        return None
    from not1mm.lib.parse_udc import UdcError, contest_from_udc, parse_udc

    try:
        contest_class = contest_from_udc(parse_udc(path))
    except UdcError as exc:
        logger.warning("UDC %s cannot be loaded: %s", path.name, exc)
        return None
    unimplemented = getattr(contest_class, "UdcUnimplemented", ())
    if unimplemented:
        logger.warning(
            "UDC %s: parsed but not applied: %s",
            path.name,
            ", ".join(unimplemented),
        )
    return contest_class


def contest_basename_for_display(display_name: str) -> str | None:
    """The basename of the contest once labelled *display_name* in the picker.

    The picker used to be a hand-maintained list of short labels ("OK1WC",
    "LZ-DX", "10 10 FALL CW") kept in the .ui file, and what linked a label to
    a contest was the fold the application has always applied: lower case,
    spaces to underscores, which lands on the name of the file the contest
    lives in.  That fold also happens to be what older databases stored, so it
    has to keep resolving.  A contest's own display name is accepted too, for
    callers that have one.

    The picker no longer needs this -- it carries the basename as item data
    and labels itself with :func:`contest_picker_label` -- but stored values
    from older versions still go through here.
    """
    folded = display_name.casefold().replace(" ", "_")
    wanted = display_name.casefold()
    available = available_contests()
    for info in available:
        if info.basename.casefold() == folded:
            return info.basename
    for info in available:
        if info.display_name.casefold() == wanted:
            return info.basename
    return None


def contest_picker_entries() -> list[tuple[str, str]]:
    """The New Contest picker, in the order it is shown.

    Each entry is ``(label, basename)``: the label is what the operator reads,
    the basename is what the database stores.  Contests come first, lowest
    ``SortOrder`` first and then by display name; a plugin that does not load
    is left out so the picker still opens on the rest.
    """
    infos = _scan_contests(tolerant=True)
    infos.sort(key=lambda info: (info.sort_order, info.display_name.casefold()))
    labels = [info.picker_label for info in infos]
    counts = Counter(labels)
    # Two files may carry the same DisplayName (the AGCW pair shares only its
    # Name, but nothing stops a user copying one).  The label has to stay
    # unique so the picker cannot hide one behind the other.
    return [
        (
            label if counts[label] == 1 else f"{label} [{info.basename}]",
            info.basename,
        )
        for label, info in zip(labels, infos)
    ]


def contest_label_for_basename(basename) -> str:
    """How to show a stored contest name in the list of saved contests.

    A name this installation knows gets its picker label.  A name it no longer
    has a definition for (or a value left over from an older version) is shown
    as ``<basename> (unknown contest)``: the stored name is not hidden, and the
    operator can see at a glance that opening it needs a replacement.
    """
    # The database column is nullable; a cell always wants a string.
    if not isinstance(basename, str) or not basename:
        return "" if basename is None else str(basename)
    wanted = basename.casefold()
    try:
        infos = available_contests()
    except Exception:
        logger.warning(
            "Naming contest %r without the full registry", basename, exc_info=True
        )
        infos = _scan_contests(tolerant=True)
    for info in infos:
        if info.basename.casefold() == wanted:
            return info.picker_label
    return f"{basename} (unknown contest)"
