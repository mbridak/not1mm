"""The internal mode vocabulary and its ADIF/Cabrillo mappings.

``DXLOG.Mode`` and ``spots.mode`` use one of nine predictable values: CW,
SSB, AM, FM, RTTY, FT8, FT4, PSK and DIGI.  DIGI is the catch-all for a
digital mode the decoder did not identify.  The storage layer never sees the
rig's technical spelling (CW-R, USB-D, PSK31, ...); those are normalised on
the way in.  ADIF has no DIGI mode, so it is written as PKT there.
"""

from __future__ import annotations

INTERNAL_MODES = ("CW", "SSB", "AM", "FM", "RTTY", "FT8", "FT4", "PSK", "DIGI")
DIGITAL_MODES = ("RTTY", "FT8", "FT4", "PSK", "DIGI")

# The three Cabrillo mode groups the log and the windows display.
MODE_GROUPS = {
    "CW": ("CW",),
    "PH": ("SSB", "AM", "FM"),
    "DG": DIGITAL_MODES,
}
MODE_TO_GROUP = {mode: group for group, modes in MODE_GROUPS.items() for mode in modes}
MODE_ORDER = ("CW", "PH", "DG")

# The edit-contest ModeCategory choices and the contest classes' Mode
# declarations, mapped to the mode groups they enable.
MODE_CATEGORY_GROUPS = {
    "MIXED": ("CW", "PH"),
    "BOTH": ("CW", "PH"),
    "CW": ("CW",),
    "PHONE": ("PH",),
    "SSB": ("PH",),
    "RTTY": ("DG",),
    "DIGITAL": ("DG",),
}


def groups_from_text(value) -> tuple | None:
    """The mode groups named by a contest Mode/ModeCategory, or None."""
    text = str(value or "").strip().upper()
    if not text:
        return None
    groups = MODE_CATEGORY_GROUPS.get(text)
    if groups is None:
        return None
    return tuple(group for group in MODE_ORDER if group in groups)


def contest_mode_groups(contest) -> tuple:
    """The mode groups the contest itself supports (CW, PH, DG)."""
    return groups_from_text(getattr(contest, "Mode", "BOTH")) or (
        "CW",
        "PH",
        "DG",
    )


def valid_mode_groups(contest, settings=None) -> tuple:
    """The contest's mode groups filtered by the selected edit-menu category."""
    contest_groups = contest_mode_groups(contest)
    if settings is None:
        settings = getattr(contest, "contest_settings", {}) or {}
    selected = groups_from_text(settings.get("ModeCategory", ""))
    if selected is None:
        return contest_groups
    allowed = set(contest_groups) & set(selected)
    return tuple(group for group in MODE_ORDER if group in allowed)


# The ADIF mode/submode pair each internal mode exports as.  FT4 is the only
# one Cabrillo/ADIF nests under another mode; DIGI has no ADIF spelling of its
# own, so PKT is the closest real mode.
_ADIF_MODES = {
    "SSB": ("SSB", None),
    "AM": ("AM", None),
    "FM": ("FM", None),
    "CW": ("CW", None),
    "RTTY": ("RTTY", None),
    "FT8": ("FT8", None),
    "FT4": ("MFSK", "FT4"),
    "PSK": ("PSK", None),
    "DIGI": ("PKT", None),
}

# UDC rule tokens that are not a one-to-one internal mode.  USB/LSB have lost
# their sideband, so they are phone; DIGI is a digital group for rules such as
# ARRL Field Day's "DIGI, 2".
MODE_RULE_GROUPS = {
    "SSB": frozenset({"SSB", "AM"}),
    "DIGI": frozenset({"DIGI", "FT8", "FT4"}),
}


def normalize_mode(mode: str, strict: bool = False) -> str:
    """Map a rig/ADIF mode to the internal vocabulary.

    With *strict* set, a token that is not a known mode returns "" instead of
    becoming the DIGI catch-all.  The UDC rule parser uses that to tell a mode
    token from a band, continent or country token.
    """
    text = str(mode or "").strip().upper()
    if not text:
        return ""
    if text.startswith("CW"):
        return "CW"
    if text in ("LSB", "USB", "SSB", "PH"):
        return "SSB"
    if text in ("FM", "NFM", "FM-N", "FMN", "WBFM"):
        return "FM"
    if text.startswith("RTT") or text in ("RY", "FSK"):
        return "RTTY"
    if "PSK" in text:
        return "PSK"
    if text.startswith(("DIGI", "DATA", "PKT")):
        return "DIGI"
    if text in ("FT8", "FT4", "AM"):
        return text
    return "" if strict else "DIGI"


def rule_mode(token: str) -> frozenset[str] | None:
    """The internal modes a UDC rule token stands for, or None."""
    mode = normalize_mode(token, strict=True)
    if not mode:
        return None
    return MODE_RULE_GROUPS.get(mode, frozenset({mode}))


def normalize_adif_mode(mode: str | None, submode: str | None = None) -> str:
    """Map an ADIF MODE/SUBMODE pair to the internal vocabulary."""
    primary = str(mode or "").strip().upper()
    sub = str(submode or "").strip().upper()
    if primary == "SSB":
        return "SSB"
    if primary == "MFSK":
        return "FT4" if sub == "FT4" else "DIGI"
    return normalize_mode(primary)


def adif_mode_pair(mode: str) -> tuple[str, str | None]:
    """The ADIF (MODE, SUBMODE) pair for an internal mode."""
    mode = normalize_mode(mode)
    if not mode:
        return "", None
    return _ADIF_MODES.get(mode, ("PKT", None))


def spot_mode_queries(mode: str) -> tuple[str, ...]:
    """The log modes a spot of *mode* can match.

    A DIGI spot stands for any digital mode; a specific digital spot only
    matches its own mode.  This keeps per-mode multiplier counts separate.
    """
    mode = normalize_mode(mode)
    if mode == "DIGI":
        return DIGITAL_MODES
    return (mode,) if mode else ()


def logged_mode_clears(mode: str) -> tuple[str, ...]:
    """The spot modes a just-logged contact of *mode* makes worked.

    A specific digital QSO also clears the generic DIGI spots, because those
    could have been that mode.  A DIGI QSO only clears the generic spots.
    """
    mode = normalize_mode(mode)
    if mode in ("RTTY", "FT8", "FT4", "PSK"):
        return (mode, "DIGI")
    return (mode,) if mode else ()


def default_cabrillo_mode(mode: str) -> str:
    """The generic Cabrillo mode code for an internal mode.

    FM is phone by default: only a VHF/UHF sponsor that treats FM as its own
    mode overrides this and writes ``FM``.
    """
    mode = normalize_mode(mode)
    if not mode:
        return ""
    if mode in ("SSB", "AM", "FM"):
        return "PH"
    if mode == "CW":
        return "CW"
    if mode == "RTTY":
        return "RY"
    if mode == "PSK":
        return "PS"
    return "DG"  # FT8, FT4, DIGI
