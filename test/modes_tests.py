"""The internal mode vocabulary, ADIF mapping and DIGI matching."""

import pytest

from not1mm.lib.modes import (
    DIGITAL_MODES,
    adif_mode_pair,
    default_cabrillo_mode,
    logged_mode_clears,
    normalize_adif_mode,
    normalize_mode,
    rule_mode,
    spot_mode_queries,
)


@pytest.mark.parametrize(
    "mode, expected",
    [
        ("CW", "CW"),
        ("CW-R", "CW"),
        ("CWR", "CW"),
        ("SSB", "SSB"),
        ("USB", "SSB"),
        ("LSB", "SSB"),
        ("PH", "SSB"),
        ("AM", "AM"),
        ("FM", "FM"),
        ("NFM", "FM"),
        ("RTTY", "RTTY"),
        ("FSK", "RTTY"),
        ("RTTY-R", "RTTY"),
        ("FT8", "FT8"),
        ("FT4", "FT4"),
        ("PSK", "PSK"),
        ("PSK31", "PSK"),
        ("PSK63", "PSK"),
        ("BPSK31", "PSK"),
        ("USB-D", "DIGI"),
        ("LSB-D", "DIGI"),
        ("AM-D", "DIGI"),
        ("FM-D", "DIGI"),
        ("8PSK125", "PSK"),
        ("PKTDATA", "DIGI"),
        ("DIGI-U", "DIGI"),
        ("OLIVIA", "DIGI"),
        ("unknown", "DIGI"),
        ("", ""),
    ],
)
def test_normalize_mode(mode, expected):
    assert normalize_mode(mode) == expected


@pytest.mark.parametrize(
    "token, expected",
    [
        ("CW", "CW"),
        ("USB", "SSB"),
        ("LSB", "SSB"),
        ("DIGI", "DIGI"),
        ("PKT", "DIGI"),
        ("20m", ""),
        ("MY", ""),
        ("OtherContinent", ""),
    ],
)
def test_normalize_mode_strict(token, expected):
    assert normalize_mode(token, strict=True) == expected


@pytest.mark.parametrize(
    "mode, adif, submode",
    [
        ("CW", "CW", None),
        ("SSB", "SSB", None),
        ("AM", "AM", None),
        ("FM", "FM", None),
        ("RTTY", "RTTY", None),
        ("FT8", "FT8", None),
        ("FT4", "MFSK", "FT4"),
        ("PSK", "PSK", None),
        ("DIGI", "PKT", None),
    ],
)
def test_adif_mode_pair(mode, adif, submode):
    assert adif_mode_pair(mode) == (adif, submode)


@pytest.mark.parametrize(
    "mode, submode, expected",
    [
        ("SSB", "USB", "SSB"),
        ("SSB", "LSB", "SSB"),
        ("AM", None, "AM"),
        ("FM", None, "FM"),
        ("CW", "PCW", "CW"),
        ("RTTY", None, "RTTY"),
        ("FT8", None, "FT8"),
        ("MFSK", "FT4", "FT4"),
        ("MFSK", "MFSK16", "DIGI"),
        ("PSK", "PSK31", "PSK"),
        ("PKT", None, "DIGI"),
        ("OLIVIA", None, "DIGI"),
    ],
)
def test_normalize_adif_mode(mode, submode, expected):
    assert normalize_adif_mode(mode, submode) == expected


def test_rule_mode():
    assert rule_mode("USB") == frozenset({"SSB", "AM"})
    assert rule_mode("LSB") == frozenset({"SSB", "AM"})
    assert rule_mode("SSB") == frozenset({"SSB", "AM"})
    assert rule_mode("DIGI") == frozenset({"DIGI", "FT8", "FT4"})
    assert rule_mode("PKT") == frozenset({"DIGI", "FT8", "FT4"})
    assert rule_mode("CW") == frozenset({"CW"})
    assert rule_mode("20m") is None


def test_spot_mode_queries():
    assert set(spot_mode_queries("DIGI")) == set(DIGITAL_MODES)
    assert spot_mode_queries("FT8") == ("FT8",)
    assert spot_mode_queries("SSB") == ("SSB",)


def test_logged_mode_clears():
    assert logged_mode_clears("FT8") == ("FT8", "DIGI")
    assert logged_mode_clears("RTTY") == ("RTTY", "DIGI")
    assert logged_mode_clears("DIGI") == ("DIGI",)
    assert logged_mode_clears("SSB") == ("SSB",)


def test_default_cabrillo_mode_for_digi():
    assert default_cabrillo_mode("DIGI") == "DG"
    assert default_cabrillo_mode("FT4") == "DG"
    assert default_cabrillo_mode("PSK") == "PS"


def test_default_cabrillo_mode_treats_fm_as_phone():
    assert default_cabrillo_mode("FM") == "PH"
    assert default_cabrillo_mode("NFM") == "PH"
