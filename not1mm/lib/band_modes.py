"""Derive the band/mode switch columns for a loaded contest.

This module is deliberately Qt-free.  It answers which mode columns and band
buttons the legacy entry switch panel should show for a contest, with an
eventual generated selector consuming the same plain data.
"""

from __future__ import annotations

from typing import NamedTuple

from not1mm.lib.ham_utility import BANDS, band_name_for_mhz, fakefreq
from not1mm.lib.modes import MODE_CATEGORY_GROUPS, normalize_mode

SWITCH_MODE_ORDER = ("CW", "SSB", "RTTY", "FM")
DEFAULT_BANDS = ("160m", "80m", "40m", "20m", "15m", "10m")

_MODE_GROUP_TO_SWITCH = {"CW": ("CW",), "PH": ("SSB",), "DG": ("RTTY",)}

# Categories from the edit-contest dialog, reusing the shared mode-group
# vocabulary, plus legacy categories the old hide_band_mode() table accepted.
_CATEGORY_SWITCH_MODES = {
    category: tuple(
        switch_mode for group in groups for switch_mode in _MODE_GROUP_TO_SWITCH[group]
    )
    for category, groups in MODE_CATEGORY_GROUPS.items()
}
_CATEGORY_SWITCH_MODES.update(
    {
        "SSB+CW": ("CW", "SSB"),
        "SSB+CW+FM": ("CW", "SSB", "FM"),
        "SSB+CW+DIGITAL": ("CW", "SSB", "RTTY"),
        "PSK": ("RTTY",),
        "FM": ("FM",),
    }
)

_RIG_MODE_TO_SWITCH = {
    "CW": "CW",
    "SSB": "SSB",
    "AM": "SSB",
    "FM": "FM",
    "RTTY": "RTTY",
    "PSK": "RTTY",
    "DIGI": "RTTY",
    "FT8": "RTTY",
    "FT4": "RTTY",
}


class BandModeColumn(NamedTuple):
    """One switch-panel column: a mode and its ordered band names."""

    mode: str
    bands: tuple[str, ...]


def _category_switch_modes(value) -> tuple[str, ...]:
    text = str(value or "").strip().upper()
    if not text:
        return ()
    modes = _CATEGORY_SWITCH_MODES.get(text)
    if modes is None:
        return ()
    return tuple(mode for mode in SWITCH_MODE_ORDER if mode in modes)


def switch_modes_for_category(value) -> tuple[str, ...]:
    """Return the switch modes selected by a ModeCategory string."""
    return _category_switch_modes(value)


def _contest_switch_modes(contest) -> tuple[str, ...]:
    modes = _category_switch_modes(getattr(contest, "Mode", ""))
    if modes:
        return modes
    return ("CW", "SSB")


def _switch_modes(contest, contest_settings, current_mode) -> tuple[str, ...]:
    contest_mode_text = str(getattr(contest, "Mode", "") or "").strip().upper()
    category_modes = _category_switch_modes(
        (contest_settings or {}).get("ModeCategory", "")
    )
    contest_modes = _contest_switch_modes(contest)

    if category_modes:
        if contest_mode_text in ("", "BOTH", "MIXED"):
            modes = category_modes
        else:
            allowed = set(contest_modes)
            modes = tuple(mode for mode in category_modes if mode in allowed)
            if not modes:
                modes = contest_modes
    else:
        modes = contest_modes

    rig_switch_mode = _rig_switch_mode(current_mode)
    if rig_switch_mode not in modes:
        modes = modes + (rig_switch_mode,)
    return tuple(mode for mode in SWITCH_MODE_ORDER if mode in modes)


def _rig_switch_mode(mode) -> str:
    if not mode:
        return ""
    text = str(mode).strip().upper()
    known = (
        text in {"AM", "FM", "LSB", "USB", "SSB", "PH", "CW", "RTTY", "FT8", "FT4"}
        or text.startswith(("CW", "RTT", "PSK", "DIGI", "DATA", "PKT", "FSK", "RY"))
        or text.startswith(("USB", "LSB", "FM", "AM"))
    )
    if not known:
        return ""
    internal = normalize_mode(text)
    return _RIG_MODE_TO_SWITCH.get(internal, "")


def _canonical_order(names) -> tuple[str, ...]:
    wanted = set(names)
    return tuple(band.name for band in BANDS if band.name in wanted)


def _contest_bands(contest) -> tuple[str, ...]:
    raw_bands = getattr(contest, "Bands", ()) or ()
    names = set()
    for value in raw_bands:
        name = band_name_for_mhz(value)
        if name:
            names.add(name)
    return _canonical_order(names)


def _preference_bands(pref) -> tuple[str, ...]:
    pref = pref or {}
    raw_bands = pref.get("bands", []) if isinstance(pref, dict) else []
    names = {str(name) for name in raw_bands}
    return _canonical_order(names)


def _bands_for(contest, pref) -> tuple[str, ...]:
    contest_bands = _contest_bands(contest)
    pref_bands = _preference_bands(pref)
    if contest_bands:
        if pref_bands:
            selected = tuple(band for band in contest_bands if band in pref_bands)
            if selected:
                return selected
        return contest_bands
    if pref_bands:
        return pref_bands
    return _canonical_order(DEFAULT_BANDS)


def build_band_mode_columns(
    contest,
    contest_settings=None,
    pref=None,
    current_mode=None,
) -> tuple[BandModeColumn, ...]:
    """Return the ordered band/mode columns to show for *contest*.

    Bands come from the contest's ``Bands`` tuple (MHz values) when declared,
    otherwise from the user's ``pref["bands"]`` and finally the default HF
    bands.  When both contest and preference bands are present, the preference
    filters the contest bands; an empty intersection falls back to the contest
    bands rather than showing nothing.

    Modes come from the contest's ``Mode`` and the selected ``ModeCategory``,
    preserving the old switch-panel categories.  The current rig mode is always
    included as an extra column so the operator can switch back to it.

    Bands for which the legacy fake frequency table has no frequency for a
    mode are omitted from that mode's column, so no dead buttons are created.
    """
    if contest_settings is None:
        contest_settings = getattr(contest, "contest_settings", {}) or {}
    modes = _switch_modes(contest, contest_settings, current_mode)
    bands = _bands_for(contest, pref)
    columns = []
    for mode in modes:
        usable = tuple(band for band in bands if fakefreq(band, mode))
        if usable:
            columns.append(BandModeColumn(mode, usable))
    return tuple(columns)
