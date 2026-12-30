"""Contest-derived band/mode switch columns (Qt-free policy helper)."""

from types import SimpleNamespace

import pytest

from not1mm.lib.band_modes import BandModeColumn, build_band_mode_columns
from not1mm.lib.ham_utility import band_name_for_mhz


def _contest(mode="BOTH", bands=(1.8, 3.5, 7, 14, 21, 28)):
    return SimpleNamespace(Mode=mode, Bands=bands)


def _columns(contest, category="SSB+CW", pref=None, current_mode=None):
    settings = {"ModeCategory": category} if category is not None else {}
    return build_band_mode_columns(
        contest,
        contest_settings=settings,
        pref=pref,
        current_mode=current_mode,
    )


def test_band_name_lookup_and_validation():
    assert band_name_for_mhz(1.8) == "160m"
    assert band_name_for_mhz(3.5) == "80m"
    assert band_name_for_mhz(14) == "20m"
    assert band_name_for_mhz(50) == "6m"
    assert band_name_for_mhz(5650) == "6cm"
    assert band_name_for_mhz(2300) == "13cm"
    assert band_name_for_mhz("not-a-frequency") == ""
    assert band_name_for_mhz(0) == ""
    assert band_name_for_mhz(1) == ""


def test_hf_contest_columns_and_canonical_order():
    contest = _contest(bands=(28, 144, 3.5, 14, 50, 7))
    columns = _columns(contest)
    assert columns == (
        BandModeColumn("CW", ("80m", "40m", "20m", "10m", "6m", "2m")),
        BandModeColumn("SSB", ("80m", "40m", "20m", "10m", "6m", "2m")),
    )
    assert columns[0].mode == "CW"
    mode, bands = columns[0]
    assert mode == "CW"
    assert bands == ("80m", "40m", "20m", "10m", "6m", "2m")


def test_single_band_contest():
    columns = _columns(_contest(bands=(28,)))
    assert columns == (
        BandModeColumn("CW", ("10m",)),
        BandModeColumn("SSB", ("10m",)),
    )


def test_vhf_contest_omits_bands_without_fake_frequency():
    contest = _contest(
        bands=(50, 144, 222, 432, 902, 1296, 2300, 3300, 5650, 10000, 24000, 47000)
    )
    columns = _columns(contest)
    expected = ("6m", "2m", "1.25m", "70cm", "33cm", "23cm", "6cm", "3cm")
    assert columns[0].bands == expected
    assert columns[1].bands == expected


@pytest.mark.parametrize(
    ("mode", "category", "expected_modes"),
    [
        ("CW", "CW", ("CW",)),
        ("SSB", "SSB", ("SSB",)),
        ("SSB", "PHONE", ("SSB",)),
        ("RTTY", "RTTY", ("RTTY",)),
        ("BOTH", "DIGITAL", ("RTTY",)),
        ("BOTH", "MIXED", ("CW", "SSB")),
        ("BOTH", "BOTH", ("CW", "SSB")),
        ("BOTH", "SSB+CW", ("CW", "SSB")),
        ("BOTH", "SSB+CW+FM", ("CW", "SSB", "FM")),
        ("BOTH", "SSB+CW+DIGITAL", ("CW", "SSB", "RTTY")),
        ("BOTH", "FM", ("FM",)),
        ("BOTH", "PHONE", ("SSB",)),
    ],
)
def test_mode_category_combinations(mode, category, expected_modes):
    columns = _columns(_contest(mode=mode), category=category)
    assert tuple(column.mode for column in columns) == expected_modes


def test_empty_category_falls_back_to_contest_mode():
    assert [c.mode for c in _columns(_contest("CW"), category=None)] == ["CW"]
    assert [c.mode for c in _columns(_contest("SSB"), category="")] == ["SSB"]
    assert [c.mode for c in _columns(_contest("RTTY"), category="")] == ["RTTY"]
    assert [c.mode for c in _columns(_contest("BOTH"), category="")] == [
        "CW",
        "SSB",
    ]


def test_current_rig_mode_is_always_included():
    contest = _contest("CW", (3.5, 7))
    columns = _columns(contest, category="CW", current_mode="FM")
    assert tuple(c.mode for c in columns) == ("CW", "FM")
    assert columns[1].bands == ("80m", "40m")

    columns = _columns(_contest("SSB"), category="SSB", current_mode="CW-U")
    assert tuple(c.mode for c in columns) == ("CW", "SSB")

    columns = _columns(_contest("RTTY"), category="RTTY", current_mode="USB")
    assert tuple(c.mode for c in columns) == ("SSB", "RTTY")

    columns = _columns(_contest("CW"), category="CW", current_mode="USB-D")
    assert tuple(c.mode for c in columns) == ("CW", "RTTY")


def test_current_rig_mode_matching_existing_mode_does_not_duplicate():
    columns = _columns(_contest("CW"), category="CW", current_mode="CWR")
    assert tuple(c.mode for c in columns) == ("CW",)


def test_preference_bands_filter_contest_bands():
    pref = {"bands": ["20m", "40m"]}
    columns = _columns(_contest(), category="MIXED", pref=pref)
    assert columns[0].bands == ("40m", "20m")
    assert columns[1].bands == ("40m", "20m")


def test_empty_preference_uses_contest_bands():
    columns = _columns(_contest(), category="CW", pref={"bands": []})
    assert columns[0].bands == ("160m", "80m", "40m", "20m", "15m", "10m")


def test_disjoint_preference_falls_back_to_contest_bands():
    pref = {"bands": ["6m"]}
    columns = _columns(_contest(), category="CW", pref=pref)
    assert columns[0].bands == ("160m", "80m", "40m", "20m", "15m", "10m")


def test_empty_contest_bands_use_preference_then_defaults():
    contest = _contest(bands=())
    columns = _columns(contest, category="CW", pref={"bands": ["20m", "15m"]})
    assert columns[0].bands == ("20m", "15m")

    columns = _columns(contest, category="CW", pref={"bands": []})
    assert columns[0].bands == ("160m", "80m", "40m", "20m", "15m", "10m")


def test_unknown_or_missing_current_mode_is_ignored():
    columns = _columns(_contest("CW"), category="CW", current_mode="bogus")
    assert tuple(c.mode for c in columns) == ("CW",)
    columns = _columns(_contest("CW"), category="CW", current_mode=None)
    assert tuple(c.mode for c in columns) == ("CW",)
