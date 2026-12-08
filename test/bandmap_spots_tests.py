"""The bandmap spots table: the multiplier columns and un-greening a spot.

The bandmap holds spots in its own in-memory SQLite table.  A cluster spot
arrives tagged with the contact_info() multiplier answers, so the bandmap can
paint a new multiplier green; logging that contact then clears the flag on the
spots it has made worked.
"""

from __future__ import annotations

import pytest

from not1mm.bandmap import Database, is_new_mult_spot, spot_fields
from not1mm.lib.contact_info import ContactInfo, MultInfo


def _columns(database) -> set:
    database.cursor.execute("PRAGMA table_info(spots);")
    return {row["name"] for row in database.cursor.fetchall()}


def test_the_spots_table_carries_the_multiplier_columns():
    columns = _columns(Database())
    assert {
        "band",
        "Multiplier1",
        "Multiplier2",
        "Multiplier3",
        "IsMultiplier1",
        "IsMultiplier2",
        "IsMultiplier3",
        "IsDupe",
        "IsInvalid",
    } <= columns


def test_a_tagged_spot_stores_its_multiplier_answers():
    database = Database()
    database.addspot(
        {
            "callsign": "DL1ABC",
            "freq": 14020.0,
            "band": "20m",
            "comment": "CW",
            "Multiplier1": "DL",
            "Multiplier2": "14",
            "IsMultiplier1": 1,
            "IsMultiplier2": 0,
            "IsDupe": 0,
            "IsInvalid": 0,
        }
    )
    spot = database.getspots()[0]
    assert spot["band"] == 14.0
    assert spot["Multiplier1"] == "DL"
    assert spot["Multiplier2"] == "14"
    assert spot["Multiplier3"] == ""
    assert spot["IsMultiplier1"] == 1
    assert spot["IsMultiplier2"] == 0
    assert spot["IsMultiplier3"] == 0


def test_an_untagged_spot_defaults_its_multiplier_answers():
    """The MARKDX and context-menu paths add a spot without any lookup."""
    database = Database()
    database.addspot({"callsign": "K5ABC", "freq": 7020.0, "comment": "CQ"})
    spot = database.getspots()[0]
    assert spot["band"] == 7.0
    assert spot["Multiplier1"] == ""
    assert spot["IsMultiplier1"] == 0
    assert spot["IsDupe"] == 0
    assert spot["IsInvalid"] == 0


def test_is_new_mult_spot_reads_any_of_the_three_bits():
    assert is_new_mult_spot({"IsMultiplier1": 1}) is True
    assert is_new_mult_spot({"IsMultiplier3": 1}) is True
    assert is_new_mult_spot({"IsMultiplier1": 0, "IsMultiplier2": 0}) is False
    assert is_new_mult_spot({}) is False


def test_logging_clears_the_matching_spot():
    database = Database()
    database.addspot(
        {"callsign": "DL1ABC", "freq": 14020.0, "Multiplier1": "DL", "IsMultiplier1": 1}
    )
    assert database.clear_multipliers(14.0, ["DL", "14", None]) is True
    assert database.getspots()[0]["IsMultiplier1"] == 0


def test_logging_leaves_another_bands_spot_alone():
    database = Database()
    database.addspot(
        {"callsign": "DL1ABC", "freq": 7020.0, "Multiplier1": "DL", "IsMultiplier1": 1}
    )
    assert database.clear_multipliers(14.0, ["DL", None, None]) is False
    assert database.getspots()[0]["IsMultiplier1"] == 1


def test_logging_leaves_a_different_value_alone():
    database = Database()
    database.addspot(
        {"callsign": "DL1ABC", "freq": 14020.0, "Multiplier1": "DL", "IsMultiplier1": 1}
    )
    assert database.clear_multipliers(14.0, ["G", None, None]) is False
    assert database.getspots()[0]["IsMultiplier1"] == 1


def test_logging_clears_each_slot_independently():
    database = Database()
    database.addspot(
        {
            "callsign": "DL1ABC",
            "freq": 14020.0,
            "Multiplier1": "DL",
            "Multiplier2": "14",
            "IsMultiplier1": 1,
            "IsMultiplier2": 1,
        }
    )
    assert database.clear_multipliers(14.0, ["DL", "14", None]) is True
    spot = database.getspots()[0]
    assert spot["IsMultiplier1"] == 0
    assert spot["IsMultiplier2"] == 0


def test_an_empty_value_is_ignored():
    database = Database()
    database.addspot({"callsign": "K5ABC", "freq": 14020.0, "IsMultiplier1": 1})
    assert database.clear_multipliers(14.0, ["", None, ""]) is False
    assert database.getspots()[0]["IsMultiplier1"] == 1


def test_spot_fields_carry_one_pair_per_multiplier():
    """The ContactInfo multipliers flatten into the spots columns in order."""
    info = ContactInfo(
        call="DL1ABC",
        mults=(
            MultInfo(name="Country", type="country", value="DL", is_new=True),
            MultInfo(name="CQ Zone", type="zone", value="14", is_new=False),
        ),
    )
    assert spot_fields(info) == {
        "IsDupe": 0,
        "IsInvalid": 0,
        "Multiplier1": "DL",
        "Multiplier2": "14",
        "IsMultiplier1": 1,
        "IsMultiplier2": 0,
    }


def test_spot_fields_leave_a_valueless_multiplier_off():
    """A multiplier with no value cannot be matched and cleared later."""
    info = ContactInfo(
        call="K5ABC",
        mults=(MultInfo(name="Zone", type="zone", value=None, is_new=True),),
    )
    fields = spot_fields(info)
    assert fields["Multiplier1"] == ""
    assert fields["IsMultiplier1"] == 0


def test_spot_fields_carry_the_dupe_and_invalid_flags():
    info = ContactInfo(call="K5ABC", is_dupe=True, is_invalid=True)
    fields = spot_fields(info)
    assert fields["IsDupe"] == 1
    assert fields["IsInvalid"] == 1


def test_spot_fields_of_a_contest_without_mults():
    assert spot_fields(ContactInfo(call="K5ABC")) == {"IsDupe": 0, "IsInvalid": 0}


@pytest.mark.parametrize(
    "comment, radio_mode, expected",
    [
        ("CW 599", "USB", "CW"),
        ("RTTY", "", "RTTY"),
        ("FT8", "", "FT8"),
        ("FT4", "", "FT4"),
        ("599", "USB", "USB"),
        ("", "", ""),
    ],
)
def test_spot_mode_prefers_the_comment(comment, radio_mode, expected):
    from not1mm.__main__ import spot_mode

    assert spot_mode({"comment": comment}, radio_mode) == expected
