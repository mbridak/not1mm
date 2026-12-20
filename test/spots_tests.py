"""The spots store: the multiplier columns, ingestion and un-greening.

The store owns the in-memory SQLite table.  A cluster spot arrives tagged
with the contact_info() multiplier answers, so the bandmap can paint a new
multiplier green; logging that contact then clears the flag on the spots it
has made worked.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from not1mm.lib import spots as spots_module
from not1mm.lib.contact_info import ContactInfo, MultInfo
from not1mm.lib.spots import Spots, spot_fields, spot_matches_level, spot_mode


def _columns(database) -> set:
    database.cursor.execute("PRAGMA table_info(spots);")
    return {row["name"] for row in database.cursor.fetchall()}


def test_the_spots_table_carries_the_multiplier_columns():
    columns = _columns(Spots())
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
        "IsMarked",
        "bearing",
    } <= columns


def test_a_tagged_spot_stores_its_multiplier_answers():
    database = Spots()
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
    """The mark and context-menu paths add a spot without any lookup."""
    database = Spots()
    database.addspot({"callsign": "K5ABC", "freq": 7020.0, "comment": "CQ"})
    spot = database.getspots()[0]
    assert spot["band"] == 7.0
    assert spot["Multiplier1"] == ""
    assert spot["IsMultiplier1"] == 0
    assert spot["IsDupe"] == 0
    assert spot["IsInvalid"] == 0
    assert spot["IsMarked"] == 0


def test_new_mult_spot_counts_group_by_value_band_and_mode():
    store = Spots()
    rows = [
        ("DL1AAA", 14020.0, "CW", "DL", 1),
        ("DL2AAA", 14021.0, "CW", "DL", 1),
        ("DL3AAA", 14025.0, "SSB", "DL", 1),
        ("DL4AAA", 7020.0, "CW", "DL", 1),
        ("JA1AAA", 14030.0, "CW", "DL", 0),
    ]
    for call, freq, mode, mult, is_new in rows:
        store.addspot(
            {
                "callsign": call,
                "freq": freq,
                "mode": mode,
                "Multiplier1": mult,
                "IsMultiplier1": is_new,
            }
        )
    counts = store.get_new_mult_spot_counts(1)
    assert {
        (row["mult"], row["band"], row["mode"], row["count"]) for row in counts
    } == {
        ("DL", 14.0, "CW", 2),
        ("DL", 14.0, "SSB", 1),
        ("DL", 7.0, "CW", 1),
    }
    assert store.get_new_mult_spot_counts(2) == []


def test_new_mult_spot_click_finds_latest_matching_cell():
    store = Spots()
    rows = [
        ("OLD", 14020.0, "CW", "2026-12-19 12:00:00", "DL", 1),
        ("NEW", 14021.0, "CW", "2026-12-19 12:05:00", "DL", 1),
        ("PHONE", 14200.0, "SSB", "2026-12-19 12:06:00", "DL", 1),
        ("OTHERBAND", 7021.0, "CW", "2026-12-19 12:07:00", "DL", 1),
        ("NOTNEW", 14022.0, "CW", "2026-12-19 12:08:00", "DL", 0),
    ]
    for call, freq, mode, ts, mult, is_new in rows:
        store.addspot(
            {
                "callsign": call,
                "freq": freq,
                "mode": mode,
                "ts": ts,
                "Multiplier1": mult,
                "IsMultiplier1": is_new,
            }
        )
    assert (
        store.get_new_mult_spot(1, "DL", band=14.0, modes=("CW",))["callsign"] == "NEW"
    )
    assert (
        store.get_new_mult_spot(1, "DL", band=14.0, modes=("SSB", "AM", "FM"))[
            "callsign"
        ]
        == "PHONE"
    )
    assert store.get_new_mult_spot(1, "DL")["callsign"] == "OTHERBAND"
    assert (
        store.get_new_mult_spot(1, "DL", band=7.0, modes=("CW",))["callsign"]
        == "OTHERBAND"
    )
    assert store.get_new_mult_spot(1, "DL", band=14.0, modes=("RTTY",)) is None


def _mults(*values, per=("Band",)):
    return [
        MultInfo(name="M", type="m", value=value, is_new=True, per=per)
        for value in values
    ]


def test_logging_clears_the_matching_spot():
    database = Spots()
    database.addspot(
        {"callsign": "DL1ABC", "freq": 14020.0, "Multiplier1": "DL", "IsMultiplier1": 1}
    )
    contact = {"Band": 14.0, "Mode": "CW"}
    assert database.clear_multipliers(contact, _mults("DL", "14", None)) is True
    assert database.getspots()[0]["IsMultiplier1"] == 0


def test_logging_leaves_another_bands_spot_alone():
    database = Spots()
    database.addspot(
        {"callsign": "DL1ABC", "freq": 7020.0, "Multiplier1": "DL", "IsMultiplier1": 1}
    )
    contact = {"Band": 14.0, "Mode": "CW"}
    assert database.clear_multipliers(contact, _mults("DL", None, None)) is False
    assert database.getspots()[0]["IsMultiplier1"] == 1


def test_logging_leaves_a_different_value_alone():
    database = Spots()
    database.addspot(
        {"callsign": "DL1ABC", "freq": 14020.0, "Multiplier1": "DL", "IsMultiplier1": 1}
    )
    contact = {"Band": 14.0, "Mode": "CW"}
    assert database.clear_multipliers(contact, _mults("G", None, None)) is False
    assert database.getspots()[0]["IsMultiplier1"] == 1


def test_logging_clears_each_slot_independently():
    database = Spots()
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
    contact = {"Band": 14.0, "Mode": "CW"}
    assert database.clear_multipliers(contact, _mults("DL", "14", None)) is True
    spot = database.getspots()[0]
    assert spot["IsMultiplier1"] == 0
    assert spot["IsMultiplier2"] == 0


def test_an_empty_value_is_ignored():
    database = Spots()
    database.addspot({"callsign": "K5ABC", "freq": 14020.0, "IsMultiplier1": 1})
    contact = {"Band": 14.0, "Mode": "CW"}
    assert database.clear_multipliers(contact, _mults("", None, "")) is False
    assert database.getspots()[0]["IsMultiplier1"] == 1


def test_logging_a_digital_mode_clears_generic_digi_spots():
    database = Spots()
    database.addspot(
        {
            "callsign": "DL1ABC",
            "freq": 14080.0,
            "mode": "DIGI",
            "Multiplier1": "DL",
            "IsMultiplier1": 1,
        }
    )
    contact = {"Band": 14.0, "Mode": "FT8"}
    assert database.clear_multipliers(contact, _mults("DL", per=("Mode",))) is True
    assert database.getspots()[0]["IsMultiplier1"] == 0


def test_logging_digi_leaves_a_specific_digital_spot():
    database = Spots()
    database.addspot(
        {
            "callsign": "DL1ABC",
            "freq": 14080.0,
            "mode": "FT8",
            "Multiplier1": "DL",
            "IsMultiplier1": 1,
        }
    )
    contact = {"Band": 14.0, "Mode": "DIGI"}
    assert database.clear_multipliers(contact, _mults("DL", per=("Mode",))) is False
    assert database.getspots()[0]["IsMultiplier1"] == 1


def test_a_global_multiplier_clears_on_every_band():
    database = Spots()
    for freq in (7020.0, 14020.0):
        database.addspot(
            {
                "callsign": f"DL{freq:.0f}",
                "freq": freq,
                "Multiplier1": "DL",
                "IsMultiplier1": 1,
            }
        )
    contact = {"Band": 14.0, "Mode": "CW"}
    assert database.clear_multipliers(contact, _mults("DL", per=())) is True
    assert all(spot["IsMultiplier1"] == 0 for spot in database.getspots())


def test_a_per_mode_multiplier_checks_the_mode():
    database = Spots()
    database.addspot(
        {
            "callsign": "DL1ABC",
            "freq": 14020.0,
            "mode": "CW",
            "Multiplier1": "DL",
            "IsMultiplier1": 1,
        }
    )
    database.addspot(
        {
            "callsign": "DL2ABC",
            "freq": 14200.0,
            "mode": "PH",
            "Multiplier1": "DL",
            "IsMultiplier1": 1,
        }
    )
    contact = {"Band": 14.0, "Mode": "CW"}
    assert database.clear_multipliers(contact, _mults("DL", per=("Mode",))) is True
    spots = {spot["callsign"]: spot for spot in database.getspots()}
    assert spots["DL1ABC"]["IsMultiplier1"] == 0
    assert spots["DL2ABC"]["IsMultiplier1"] == 1


def test_a_band_and_mode_multiplier_needs_both():
    database = Spots()
    database.addspot(
        {
            "callsign": "DL1ABC",
            "freq": 14020.0,
            "mode": "CW",
            "Multiplier1": "DL",
            "IsMultiplier1": 1,
        }
    )
    contact = {"Band": 7.0, "Mode": "CW"}
    assert (
        database.clear_multipliers(contact, _mults("DL", per=("Band", "Mode"))) is False
    )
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
        "Points": 0,
        "bearing": None,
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


def test_spot_fields_carry_the_bearing():
    assert spot_fields(ContactInfo(call="K5ABC", beam=123.4))["bearing"] == 123


def test_spot_fields_of_a_contest_without_mults():
    assert spot_fields(ContactInfo(call="K5ABC")) == {
        "IsDupe": 0,
        "IsInvalid": 0,
        "Points": 0,
        "bearing": None,
    }


@pytest.mark.parametrize(
    "comment, radio_mode, expected",
    [
        ("CW 599", "USB", "CW"),
        ("RTTY", "", "RTTY"),
        ("FT8", "", "FT8"),
        ("FT4", "", "FT4"),
        ("PSK31", "", "PSK"),
        ("PSK63", "", "PSK"),
        ("PSK", "", "PSK"),
        ("USB", "", "SSB"),
        ("LSB", "", "SSB"),
        ("SSB", "", "SSB"),
        ("AM", "", "AM"),
        ("FM", "", "FM"),
        ("599", "USB", "SSB"),
        ("", "", ""),
    ],
)
def test_spot_mode_prefers_the_comment(comment, radio_mode, expected):
    assert spot_mode({"comment": comment}, radio_mode) == expected


@pytest.mark.parametrize(
    "freq, expected",
    [
        (14_010.0, "CW"),
        (14_080.0, "DIGI"),
        (14_200.0, "SSB"),
        (10_120.0, "CW"),
        (10_140.0, "DIGI"),
        (7_010.0, "CW"),
        (7_045.0, "DIGI"),
        (7_100.0, "SSB"),
        (50_100.0, ""),  # VHF bands have no CW/SSB plan here
    ],
)
def test_spot_mode_falls_back_to_the_band_edges(freq, expected):
    assert spot_mode({"freq": freq}, "") == expected


def _add(store, call, ts, comment="", marked=False):
    store.addspot(
        {
            "callsign": call,
            "freq": 14020.0,
            "ts": ts,
            "comment": comment,
            "IsMarked": marked,
        }
    )


def _row(store, call):
    return next(
        spot for spot in store.getspotsinband(0.0, 30000.0) if spot["callsign"] == call
    )


def test_addspot_stores_the_points():
    store = Spots()
    store.addspot({"callsign": "DL1ABC", "freq": 14020.0, "Points": 7})
    assert store.getspots()[0]["Points"] == 7


def test_ingest_stores_a_raw_cluster_spot():
    store = Spots()
    enriched = store.ingest(
        {
            "callsign": "DL1ABC",
            "freq": 14020.0,
            "spotter": "N0AA",
            "comment": "CW 599",
            "ts": "2026-12-10 12:00:00",
        }
    )
    assert enriched["callsign"] == "DL1ABC"
    assert enriched["freq"] == 14020.0
    spot = store.getspots()[0]
    assert spot["callsign"] == "DL1ABC"
    assert spot["band"] == 14.0
    assert spot["comment"] == "CW 599"


def test_ingest_tags_the_contact_info_answers(monkeypatch):
    contest = SimpleNamespace(cabrillo_mode=lambda mode: mode)
    main = SimpleNamespace(contest=contest, radio_state={"mode": "USB"})
    seen = {}

    def fake_build(parent, contest, call, band=None, mode=None, context=None):
        seen.update(parent=parent, contest=contest, call=call, band=band, mode=mode)
        return ContactInfo(
            call=call,
            points=3,
            mults=(MultInfo(name="Country", type="country", value="DL", is_new=True),),
        )

    monkeypatch.setattr(spots_module.contact_info, "build", fake_build)
    store = Spots(main)
    store.ingest(
        {"callsign": "DL1ABC", "freq": 14020.0, "comment": "CW", "spotter": "N0AA"}
    )

    assert seen == {
        "parent": main,
        "contest": main.contest,
        "call": "DL1ABC",
        "band": 14.0,
        "mode": "CW",
    }
    spot = store.getspots()[0]
    assert spot["Multiplier1"] == "DL"
    assert spot["IsMultiplier1"] == 1
    assert spot["IsDupe"] == 0
    assert spot["IsInvalid"] == 0
    assert spot["Points"] == 3
    assert spot["mode"] == "CW"


def test_refresh_recomputes_stale_flags(monkeypatch):
    contest = SimpleNamespace(DupeType=2)
    main = SimpleNamespace(contest=contest, radio_state={})
    store = Spots(main)
    store.addspot(
        {
            "callsign": "DL1ABC",
            "freq": 14020.0,
            "mode": "CW",
            "Multiplier1": "OLD",
            "Multiplier2": "14",
            "IsMultiplier1": 1,
            "IsMultiplier2": 1,
            "IsDupe": 0,
        }
    )
    seen = []
    store.changed.connect(lambda: seen.append(True))

    def fake_build(parent, contest, call, band=None, mode=None, context=None):
        return ContactInfo(
            call=call,
            is_dupe=True,
            is_invalid=True,
            points=0,
            mults=(MultInfo(name="Country", type="country", value="DL", is_new=False),),
        )

    monkeypatch.setattr(spots_module.contact_info, "build", fake_build)
    store.refresh()

    spot = store.getspots()[0]
    assert spot["Multiplier1"] == "DL"
    assert spot["IsMultiplier1"] == 0
    assert spot["Multiplier2"] == ""
    assert spot["IsMultiplier2"] == 0
    assert spot["IsDupe"] == 1
    assert spot["IsInvalid"] == 1
    assert spot["Points"] == 0
    assert seen == [True]


def test_refresh_reuses_the_lookup_for_the_same_call_band_mode(monkeypatch):
    contest = SimpleNamespace(DupeType=2)
    main = SimpleNamespace(contest=contest, radio_state={})
    store = Spots(main)
    for freq in (14020.0, 14030.0):
        store.addspot({"callsign": "DL1ABC", "freq": freq, "mode": "CW"})

    calls = []

    def fake_build(parent, contest, call, band=None, mode=None, context=None):
        calls.append((call, band, mode))
        return ContactInfo(call=call, mults=())

    monkeypatch.setattr(spots_module.contact_info, "build", fake_build)
    store.refresh()

    assert calls == [("DL1ABC", 14.0, "CW")]


def test_refresh_updates_isdupe_for_dupe_type_five(monkeypatch):
    contest = SimpleNamespace(DupeType=5)
    main = SimpleNamespace(contest=contest, radio_state={})
    store = Spots(main)
    store.addspot(
        {
            "callsign": "DL1ABC",
            "freq": 14020.0,
            "mode": "CW",
            "ts": "2020-01-01 00:00:00",
        }
    )
    seen = {}

    def fake_build(parent, contest, call, band=None, mode=None, context=None):
        seen["context"] = context
        return ContactInfo(
            call=call,
            is_dupe=True,
            is_invalid=True,
            mults=(MultInfo(name="Country", type="country", value="DL", is_new=True),),
        )

    monkeypatch.setattr(spots_module.contact_info, "build", fake_build)
    store.refresh(now=datetime(2026, 12, 12, 12, 34))

    spot = store.getspots()[0]
    assert seen["context"]["TS"] == "2026-12-12 12:34:00"
    assert spot["IsDupe"] == 1
    assert spot["IsInvalid"] == 1
    assert spot["IsMultiplier1"] == 1


def test_tick_refreshes_only_when_the_contest_asks(monkeypatch):
    class Contest:
        answer = False

        def needs_refresh(self):
            return self.answer

    contest = Contest()
    store = Spots(SimpleNamespace(contest=contest, radio_state={}))
    calls = []
    monkeypatch.setattr(store, "age", lambda: None)
    monkeypatch.setattr(store, "refresh", lambda now=None: calls.append(True))

    store.tick()
    assert calls == []

    contest.answer = True
    store.tick()
    assert calls == [True]


def test_the_housekeeping_timer_lines_up_with_the_clock_minute():
    noon = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)
    assert spots_module.millis_until_next_minute(noon) == (
        spots_module.AGE_RUN_INTERVAL + spots_module.AGE_RUN_GRACE
    )

    just_before = datetime(2026, 1, 1, 12, 0, 59, 500_000, tzinfo=UTC)
    assert spots_module.millis_until_next_minute(just_before) == 750


def test_tick_rearms_the_timer_for_the_next_minute(monkeypatch):
    store = Spots()
    monkeypatch.setattr(store, "age", lambda: None)
    store.age_timer.setInterval(123)
    store.tick()
    assert (
        spots_module.AGE_RUN_GRACE
        <= store.age_timer.interval()
        <= spots_module.AGE_RUN_INTERVAL + spots_module.AGE_RUN_GRACE
    )


def test_refresh_without_a_contest_does_nothing():
    store = Spots(SimpleNamespace(contest=None))
    store.addspot({"callsign": "DL1ABC", "freq": 14020.0, "IsDupe": 1})
    store.refresh()
    assert store.getspots()[0]["IsDupe"] == 1


def test_ingest_without_a_contest_stores_the_spot_untagged():
    store = Spots(SimpleNamespace(contest=None))
    store.ingest({"callsign": "DL1ABC", "freq": 14020.0, "spotter": "N0AA"})
    spot = store.getspots()[0]
    assert spot["callsign"] == "DL1ABC"
    assert spot["IsMultiplier1"] == 0
    assert spot["mode"] == "CW"  # 14.020 kHz is below the CW edge


def test_ingest_stores_the_normalized_mode():
    phone = Spots(SimpleNamespace(contest=None))
    phone.ingest(
        {"callsign": "DL1ABC", "freq": 14200.0, "comment": "USB", "spotter": "N0AA"}
    )
    assert phone.getspots()[0]["mode"] == "SSB"

    digital = Spots(SimpleNamespace(contest=None))
    digital.ingest(
        {"callsign": "DL1ABC", "freq": 14080.0, "comment": "FT8", "spotter": "N0AA"}
    )
    assert digital.getspots()[0]["mode"] == "FT8"


def test_ingest_emits_changed():
    store = Spots()
    seen = []
    store.changed.connect(lambda: seen.append(True))
    store.ingest({"callsign": "DL1ABC", "freq": 14020.0, "spotter": "N0AA"})
    assert seen == [True]


def test_mark_stores_a_normal_timestamp_and_the_flag():
    store = Spots()
    store.mark("DL1ABC", 14020.0, "SP", marked=True)
    spot = store.getspots()[0]
    assert spot["callsign"] == "DL1ABC"
    assert not spot["ts"].startswith("2099-")
    assert spot["IsMarked"] == 1
    assert spot["comment"] == "SP"


def test_mark_with_replace_keeps_one_spot_for_the_call():
    store = Spots()
    store.mark("CQ", 7020.0, "CQ CW", marked=True, replace=True)
    store.mark("CQ", 7030.0, "CQ CW", marked=True, replace=True)
    cq = [spot for spot in store.getspots() if spot["callsign"] == "CQ"]
    assert len(cq) == 1
    assert cq[0]["freq"] == 7030.0


def test_mark_stores_the_contact_info_answers(monkeypatch):
    """A call added at the VFO is scored like an ingested spot.

    The bandmap paints a new multiplier green from ``IsMultiplierN``, so a
    spot from ADD_SPOT/MARK_SPOT needs the multiplier columns, not just the
    dupe and the points.
    """
    contest = SimpleNamespace(cabrillo_mode=lambda mode: mode)
    main = SimpleNamespace(contest=contest, radio_state={"mode": "CW"})
    seen = {}

    def fake_build(parent, contest, call, band=None, mode=None, context=None):
        seen.update(parent=parent, contest=contest, call=call, band=band, mode=mode)
        return ContactInfo(
            call=call,
            points=1,
            mults=(
                MultInfo(name="Callsign", type="wpxprefix", value="B", is_new=True),
            ),
        )

    monkeypatch.setattr(spots_module.contact_info, "build", fake_build)
    store = Spots(main)
    store.mark("AA1B", 3516.05, "CW")

    assert seen == {
        "parent": main,
        "contest": contest,
        "call": "AA1B",
        "band": 3.5,
        "mode": "CW",
    }
    spot = store.getspots()[0]
    assert spot["Multiplier1"] == "B"
    assert spot["IsMultiplier1"] == 1
    assert spot["Points"] == 1


def test_mark_does_not_look_up_the_cq_marker(monkeypatch):
    seen = []
    monkeypatch.setattr(
        spots_module.contact_info, "build", lambda *args, **kwargs: seen.append(args)
    )
    store = Spots(SimpleNamespace(contest=object(), radio_state={"mode": "CW"}))
    store.mark("CQ", 7020.0, "CQ CW", marked=True, replace=True)
    assert seen == []
    assert store.getspots()[0]["IsMultiplier1"] == 0


def test_an_unmarked_spot_does_not_replace_a_marked_one():
    store = Spots()
    store.addspot(
        {
            "callsign": "DL1ABC",
            "freq": 14020.0,
            "comment": "marked",
            "IsMarked": 1,
        }
    )
    store.addspot({"callsign": "DL1ABC", "freq": 14020.0, "comment": "cluster"})
    spots = store.getspotsinband(0.0, 30000.0)
    assert len(spots) == 2
    assert {spot["IsMarked"] for spot in spots} == {0, 1}
    assert next(spot for spot in spots if spot["IsMarked"])["comment"] == "marked"


def test_clear_frequency_keeps_marked_spots():
    store = Spots()
    store.addspot(
        {
            "callsign": "DL1ABC",
            "freq": 14020.0,
            "comment": "marked",
            "IsMarked": 1,
        }
    )
    store.addspot(
        {"callsign": "DL2ABC", "freq": 14020.05, "comment": "cluster"},
        clear_freq=True,
    )
    calls = {spot["callsign"] for spot in store.getspotsinband(0.0, 30000.0)}
    assert calls == {"DL1ABC", "DL2ABC"}


def test_context_actions_target_one_of_two_identical_rows():
    store = Spots()
    store.addspot(
        {"callsign": "DL1ABC", "freq": 14020.0, "comment": "marked", "IsMarked": 1}
    )
    store.addspot({"callsign": "DL1ABC", "freq": 14020.0, "comment": "cluster"})
    rows = store.getspotsinband(0.0, 30000.0)
    marked_row = next(spot for spot in rows if spot["IsMarked"])

    store.set_marked(marked_row["rowid"], "DL1ABC", 14020.0, False)
    assert all(spot["IsMarked"] == 0 for spot in store.getspotsinband(0.0, 30000.0))

    store.delete_spot(marked_row["rowid"], "DL1ABC", 14020.0)
    rows = store.getspotsinband(0.0, 30000.0)
    assert len(rows) == 1
    assert rows[0]["comment"] == "cluster"


def test_set_marked_toggles_the_flag():
    store = Spots()
    store.addspot({"callsign": "DL1ABC", "freq": 14020.0})
    row = _row(store, "DL1ABC")
    store.set_marked(row["rowid"], "DL1ABC", 14020.0, True)
    assert _row(store, "DL1ABC")["IsMarked"] == 1
    store.set_marked(row["rowid"], "DL1ABC", 14020.0, False)
    assert _row(store, "DL1ABC")["IsMarked"] == 0


def test_confirm_refreshes_the_time_and_keeps_the_mark():
    store = Spots()
    store.addspot(
        {
            "callsign": "DL1ABC",
            "freq": 14020.0,
            "ts": "2020-01-01 00:00:00",
            "IsMarked": 1,
        }
    )
    store.addspot({"callsign": "DL2ABC", "freq": 14020.05})
    store.addspot({"callsign": "DL3ABC", "freq": 14020.05, "IsMarked": 1})
    row = _row(store, "DL1ABC")
    store.confirm(row["rowid"], "DL1ABC", 14020.0)

    spots = {spot["callsign"]: spot for spot in store.getspotsinband(0.0, 30000.0)}
    assert spots["DL1ABC"]["ts"] != "2020-01-01 00:00:00"
    assert spots["DL1ABC"]["IsMarked"] == 1
    assert "DL2ABC" not in spots
    assert spots["DL3ABC"]["IsMarked"] == 1


def test_delete_marks_removes_only_marked_spots():
    store = Spots()
    store.addspot({"callsign": "DL1ABC", "freq": 14020.0, "IsMarked": 1})
    store.addspot({"callsign": "DL2ABC", "freq": 14021.0})
    store.delete_marks()
    assert {spot["callsign"] for spot in store.getspots()} == {"DL2ABC"}


def test_contact_logged_clears_the_spot_it_made_worked():
    store = Spots()
    store.addspot(
        {
            "callsign": "DL1ABC",
            "freq": 14020.0,
            "Multiplier1": "DL",
            "IsMultiplier1": 1,
        }
    )
    contest = SimpleNamespace(
        DupeType=2,
        is_dupe=lambda call, band, mode, contact=None: False,
        contact_mults=lambda contact: [
            MultInfo(
                name="Country",
                type="country",
                value="DL",
                is_new=True,
                per=("Band",),
            )
        ],
    )
    store.contact_logged(contest, {"Call": "DL1ABC", "Band": 14.0, "Mode": "CW"})
    assert store.getspots()[0]["IsMultiplier1"] == 0


def test_contact_logged_removes_the_mark_on_the_logged_band_only():
    store = Spots()
    store.addspot(
        {"callsign": "DL1ABC", "freq": 7020.0, "comment": "marked", "IsMarked": 1}
    )
    store.addspot(
        {"callsign": "DL1ABC", "freq": 14020.0, "comment": "marked", "IsMarked": 1}
    )
    contest = SimpleNamespace(
        DupeType=2,
        is_dupe=lambda call, band, mode, contact=None: False,
        contact_mults=lambda contact: [],
    )
    store.contact_logged(contest, {"Call": "DL1ABC", "Band": 7.0, "Mode": "CW"})
    spots = store.getspots()
    assert len(spots) == 1
    assert spots[0]["band"] == 14.0


def test_contact_logged_refreshes_isdupe_for_the_call():
    store = Spots()
    store.addspot({"callsign": "DL1ABC", "freq": 7020.0})
    store.addspot({"callsign": "DL1ABC", "freq": 14020.0})
    contest = SimpleNamespace(
        DupeType=2,
        is_dupe=lambda call, band, mode, contact=None: band == 7.0,
        contact_mults=lambda contact: [],
    )
    store.contact_logged(contest, {"Call": "DL1ABC", "Band": 7.0, "Mode": "CW"})
    spots = {spot["band"]: spot for spot in store.getspots()}
    assert spots[7.0]["IsDupe"] == 1
    assert spots[14.0]["IsDupe"] == 0


def test_aging_deletes_old_spots_but_keeps_marked_ones(monkeypatch):
    store = Spots()
    monkeypatch.setitem(store.settings, "cluster_expire", 1)
    now = datetime.now(UTC).isoformat(" ")[:19]
    _add(store, "OLD", "2020-01-01 00:00:00")
    _add(store, "OLDMARKED", "2020-01-01 00:00:00", "old", marked=True)
    _add(store, "NEW", now)
    store.age()
    assert {spot["callsign"] for spot in store.getspots()} == {"OLDMARKED", "NEW"}


def test_aging_does_nothing_when_disabled(monkeypatch):
    store = Spots()
    monkeypatch.setitem(store.settings, "cluster_expire", 0)
    _add(store, "OLD", "2020-01-01 00:00:00")
    store.age()
    assert store.getspots()


def test_aging_emits_changed_only_when_it_deletes(monkeypatch):
    store = Spots()
    monkeypatch.setitem(store.settings, "cluster_expire", 1)
    _add(store, "OLD", "2020-01-01 00:00:00")
    seen = []
    store.changed.connect(lambda: seen.append(True))
    store.age()
    assert seen == [True]
    store.age()
    assert seen == [True]


def test_spot_matches_level_filters_by_status():
    plain = {"IsDupe": 0, "IsInvalid": 0, "IsMultiplier1": 0}
    assert spot_matches_level(plain, 0)
    assert spot_matches_level(plain, 1)
    assert spot_matches_level(plain, 2)
    assert not spot_matches_level(plain, 3)

    dupe = {**plain, "IsDupe": 1}
    assert spot_matches_level(dupe, 1)
    assert not spot_matches_level(dupe, 2)
    assert not spot_matches_level(dupe, 3)

    invalid = {**plain, "IsInvalid": 1}
    assert not spot_matches_level(invalid, 1)

    mult = {**plain, "IsMultiplier2": 1}
    assert spot_matches_level(mult, 3)


def test_ingest_stores_the_bearing(monkeypatch):
    contest = SimpleNamespace(cabrillo_mode=lambda mode: mode)
    main = SimpleNamespace(contest=contest, radio_state={"mode": "CW"})
    monkeypatch.setattr(
        spots_module.contact_info,
        "build",
        lambda *args, **kwargs: ContactInfo(call="DL1ABC", beam=123),
    )
    store = Spots(main)
    store.ingest(
        {"callsign": "DL1ABC", "freq": 14020.0, "comment": "CW", "spotter": "N0AA"}
    )
    assert store.getspots()[0]["bearing"] == 123


def test_refresh_updates_the_bearing(monkeypatch):
    contest = SimpleNamespace(cabrillo_mode=lambda mode: mode)
    main = SimpleNamespace(contest=contest, radio_state={"mode": "CW"})
    store = Spots(main)
    store.addspot({"callsign": "DL1ABC", "freq": 14020.0, "comment": "CW"})
    monkeypatch.setattr(
        spots_module.contact_info,
        "build",
        lambda *args, **kwargs: ContactInfo(call="DL1ABC", beam=200),
    )
    store.refresh()
    assert store.getspots()[0]["bearing"] == 200


def _list_store():
    store = Spots()
    store.addspot(
        {
            "callsign": "AAA",
            "freq": 7000.0,
            "band": "40m",
            "ts": "2026-01-01 00:00:00",
            "Points": 1,
            "bearing": 200,
            "IsInvalid": 1,
        }
    )
    store.addspot(
        {
            "callsign": "BBB",
            "freq": 14000.0,
            "band": "20m",
            "ts": "2026-01-02 00:00:00",
            "Points": 5,
            "bearing": 10,
            "IsDupe": 1,
        }
    )
    store.addspot(
        {
            "callsign": "CCC",
            "freq": 21000.0,
            "band": "15m",
            "ts": "2026-01-03 00:00:00",
            "Points": 3,
            "IsMultiplier1": 1,
        }
    )
    store.addspot(
        {
            "callsign": "DDD",
            "freq": 28000.0,
            "band": "10m",
            "ts": "2026-01-04 00:00:00",
            "Points": 9,
            "bearing": 300,
            "IsMarked": 1,
            "IsMultiplier2": 1,
        }
    )
    return store


def test_getspots_for_list_filters_by_level_and_shows_all_bands():
    store = _list_store()
    calls = lambda rows: [row["callsign"] for row in rows]
    assert calls(store.getspots_for_list(0)) == ["DDD", "AAA", "BBB", "CCC"]
    assert calls(store.getspots_for_list(1)) == ["DDD", "BBB", "CCC"]
    assert calls(store.getspots_for_list(2)) == ["DDD", "CCC"]
    assert calls(store.getspots_for_list(3)) == ["DDD", "CCC"]
    assert calls(store.getspots_for_list(4)) == ["DDD"]


def test_getspots_for_list_sorts():
    store = _list_store()
    calls = lambda sort: [row["callsign"] for row in store.getspots_for_list(0, sort)]
    assert calls("frequency") == ["DDD", "AAA", "BBB", "CCC"]
    assert calls("age") == ["DDD", "CCC", "BBB", "AAA"]
    assert calls("points") == ["DDD", "CCC", "BBB", "AAA"]
    assert calls("bearing") == ["DDD", "BBB", "AAA", "CCC"]
