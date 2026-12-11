"""The generic State QSO Party pair, checked against their docstrings.

Both say: "Contact via phone: 1 point / CW: 2 / digital: 2", "Multipliers:
County, State, or Country ... across all modes/bands", and the RST flavour's
exchange is "RST + County/State/Country".

Reference: the docstring of each plugin.
"""

from types import SimpleNamespace

import pytest

from not1mm.lib.contest import load_contest

SOURCES = ["qso_party_rst", "qso_party_sn"]


@pytest.mark.parametrize("source", SOURCES)
@pytest.mark.parametrize(
    "mode,expected",
    [
        ("SSB", 1),
        ("USB", 1),
        ("LSB", 1),
        ("FM", 1),
        ("AM", 1),
        ("CW", 2),
        ("CW-U", 2),
        ("CWR", 2),
        ("FT8", 2),
        ("FT4", 2),
        ("RTTY", 2),
        ("PSK31", 2),
        # DIGI is the catch-all digital mode, so SSTV counts as digital
        ("SSTV", 2),
        ("", 0),
    ],
)
def test_points_follow_the_docstring(source, mode, expected):
    ctx = SimpleNamespace(contact_is_dupe=0, contact={"Mode": mode})
    assert load_contest(source, ctx).points() == expected


@pytest.mark.parametrize("source", SOURCES)
def test_a_duplicate_scores_nothing(source):
    ctx = SimpleNamespace(contact_is_dupe=1, contact={"Mode": "CW"})
    assert load_contest(source, ctx).points() == 0


@pytest.mark.parametrize(
    "mode,expected",
    [
        # phone is RS (two characters), CW and digital are RST (three)
        ("SSB", "59"),
        ("USB", "59"),
        ("LSB", "59"),
        ("FM", "59"),
        ("AM", "59"),
        ("CW", "599"),
        ("RTTY", "599"),
        ("FT8", "599"),
    ],
)
def test_rst_prefill_uses_the_live_mode(mode, expected):
    ctx = SimpleNamespace(radio_state={"mode": mode})
    prefill = load_contest("qso_party_rst", ctx).prefill_contact("", None, None, {})
    assert prefill == {"SNT": expected, "RCV": expected}


def test_rst_prefill_needs_a_mode():
    ctx = SimpleNamespace(radio_state={"mode": ""})
    prefill = load_contest("qso_party_rst", ctx).prefill_contact("", None, None, {})
    assert prefill == {}


def test_sn_prefill_offers_the_serial():
    ctx = SimpleNamespace(current_sn=7)
    prefill = load_contest("qso_party_sn", ctx).prefill_contact("", None, None, {})
    assert prefill == {"SentNr": "007"}
