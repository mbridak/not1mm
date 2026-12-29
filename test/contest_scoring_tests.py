"""The base class's scoring machinery: the dupe question and the multipliers.

The corpus in ``contest_logs_test.py`` checks the numbers a contest produces;
this checks the machinery underneath them -- that a dupe is answered from the
declared ``DupeType``, that a multiplier is counted from the declared type
rather than by hand, and that a key can be read off a bandmap spot.
"""

from __future__ import annotations

import datetime
import importlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from not1mm.lib import plugin_common
from not1mm.lib.contest import (
    ContestBase,
    contest_metadata,
    period_dupe_check,
    period_key,
)

from contest_harness import ContestHarness, DummyProgress, discover_cases, points_of

CASES = {case.id: case for case in discover_cases()}


@pytest.fixture
def headless(monkeypatch, tmp_path):
    """Neutralise plugin_common's Qt bits, as the corpus runner does."""
    monkeypatch.setattr(plugin_common, "QProgressDialog", DummyProgress)
    monkeypatch.setattr(
        plugin_common.QCoreApplication, "processEvents", staticmethod(lambda: None)
    )
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    return tmp_path


def loaded(case_id, headless, monkeypatch):
    """A harness with the fixture imported and scored, in its own directory."""
    case = CASES[case_id]
    home = headless / f"{case.contest}-{case.name}"
    home.mkdir(parents=True, exist_ok=True)
    harness = ContestHarness(case.contest, case, home, monkeypatch)
    plugin_common.import_adif(harness)
    harness.score_log()
    return harness


def test_points_per_contact(headless, monkeypatch):
    """OK1WC scores one point a contact.

    A dupe is not scored because the caller does not ask: see
    ``test_a_dupe_gets_no_points`` for where that decision lives.
    """
    contest = loaded("ok1wc/K6GTE", headless, monkeypatch).contest
    assert contest.PointsPerContact == 1
    assert points_of(contest) == 1


def test_no_points_rule_reaches_the_main_window():
    """A scoring rule reads the contact it was given, never the parent.

    ``points()`` takes the contact and asks the contest for the station facts,
    so a plugin body that reaches through ``self.parent`` is a regression.
    """
    import ast

    offenders = []
    for path in sorted(Path("not1mm/plugins").glob("*.py")):
        text = path.read_text()
        tree = ast.parse(text)
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef) or node.name != "points":
                continue
            body = ast.get_source_segment(text, node) or ""
            if "self.parent" in body:
                offenders.append(path.name)
    assert offenders == []


def test_no_plugin_reads_the_window_dupe_flag():
    """The dupe answer is on ``ContactInfo``; plugins ask the window's
    ``is_dupe``, never the old ``contact_is_dupe`` attribute."""
    offenders = [
        path.name
        for path in sorted(Path("not1mm/plugins").glob("*.py"))
        if "contact_is_dupe" in path.read_text()
    ]
    assert offenders == []


def test_station_info_prefers_the_cached_country_facts():
    """The contest reads the station facts the main window cached."""
    contest = object.__new__(ContestBase)
    contest.parent = SimpleNamespace(
        station={"Call": "K6GTE"},
        station_info={"Call": "K6GTE", "Continent": "NA", "CountryPrefix": "K"},
    )
    assert contest.station_info["Continent"] == "NA"
    assert contest.station_info["CountryPrefix"] == "K"


def test_station_info_falls_back_to_the_station_row():
    contest = object.__new__(ContestBase)
    contest.parent = SimpleNamespace(station={"Call": "K6GTE"})
    assert contest.station_info == {"Call": "K6GTE"}


def test_multiplier_is_declared_not_hand_counted(headless, monkeypatch):
    """The count comes from the declared type and how it is counted per."""
    wpx = loaded("cq_wpx_cw/K6GTE", headless, monkeypatch).contest
    assert (wpx.MultSqlString, wpx.IsMult1Per) == ("WPXPrefix", 4)
    assert wpx.mult_sql(1) == "WPXPrefix"
    assert wpx._mult_columns(1) == ()
    assert wpx.show_mults() == 6
    assert wpx.get_mults() == {"wpxprefix": 6}

    ok1wc = loaded("ok1wc/K6GTE", headless, monkeypatch).contest
    assert (ok1wc.MultSqlString, ok1wc.IsMult1Per) == ("LASTLETTER", 1)
    # A UDC's MultiplierBands defaults to 1 (HF contest bands), so the key
    # carries its band filter.
    assert ok1wc.mult_sql(1) == (
        "CASE WHEN Band IN ('1.8', '3.5', '7.0', '14.0', '21.0', '28.0') "
        "THEN (substr(Call,-1)) END"
    )
    assert ok1wc._mult_columns(1) == ("Band",)
    assert ok1wc.get_mults() == {"wpxprefix": 6}

    wag = loaded("wag/DL1ABC", headless, monkeypatch).contest
    assert (wag.MultSqlString, wag.IsMult1Per) == ("CountryPrefix", 3)
    assert wag.get_mults() == {"country": 9}


def test_mult_count_reproduces_the_hand_written_helper(headless, monkeypatch):
    """The parameterised query gives what fetch_band_lastletter_count did."""
    harness = loaded("ok1wc/K6GTE", headless, monkeypatch)
    assert (
        harness.database.fetch_mult_key_count("substr(Call,-1)", ("Band",))["count"]
        == harness.database.fetch_band_lastletter_count()["count"]
    )


def test_mult_value_works_from_a_spot(headless, monkeypatch):
    """A bandmap spot carries only a call; a call-derived key still answers."""
    wpx = loaded("cq_wpx_cw/K6GTE", headless, monkeypatch).contest
    assert wpx.mult_value(1, {"WPXPrefix": "K5"}) == "K5"

    ok1wc = loaded("ok1wc/K6GTE", headless, monkeypatch).contest
    assert ok1wc.mult_value(1, {"Call": "OK2ABC"}) == "C"
    assert ok1wc.mult_value(1, {"Call": ""}) == ""


def test_wag_multiplier_depends_on_which_side_you_are_on(headless, monkeypatch):
    """A DL station counts DXCC entities; an outsider counts DOK districts."""
    dl = loaded("wag/DL1ABC", headless, monkeypatch).contest
    assert dl.is_german is True
    assert dl.mult_value(1, {"CountryPrefix": "DL", "NR": "C25"}) == "DL"

    outside = loaded("wag/K6GTE", headless, monkeypatch).contest
    assert outside.is_german is False
    # A special DOK is counted by its first letter, not its first character.
    assert outside.mult_value(1, {"CountryPrefix": "DL", "NR": "60CHILD"}) == "C"
    assert outside.mult_value(1, {"CountryPrefix": "DL", "NR": "NM"}) is None
    assert outside.mult_value(1, {"CountryPrefix": "OK", "NR": "123"}) is None


def test_reinitialising_wag_picks_up_a_station_change(headless, monkeypatch):
    """Editing the station call moves us to the other side of the contest.

    ``refresh_station_info`` on the main window re-runs ``init_contest`` for
    exactly this: WAG caches the side it is on, so a call change has to
    recompute ``is_german`` rather than keep the one from the old station.
    """
    harness = loaded("wag/K6GTE", headless, monkeypatch)
    contest = harness.contest
    assert contest.is_german is False

    harness.station = {"Call": "DL1ABC", "Country": "Fed. Rep. Of Germany"}
    contest.init_contest(harness.entry)
    assert contest.is_german is True


def test_needs_refresh_tracks_the_utc_period():
    contest = object.__new__(ContestBase)
    contest.PeriodMinutes = 60
    contest.PeriodAnchor = (0, 0)
    contest.RefreshDupesEveryMinute = False

    assert contest.needs_refresh(datetime.datetime(2026, 12, 12, 12, 1)) is True
    assert contest.needs_refresh(datetime.datetime(2026, 12, 12, 12, 59)) is False
    assert contest.needs_refresh(datetime.datetime(2026, 12, 12, 13, 0)) is True

    contest.RefreshDupesEveryMinute = True
    assert contest.needs_refresh(datetime.datetime(2026, 12, 12, 12, 59)) is True


@pytest.mark.parametrize(
    "ts, minutes, anchor, expected",
    [
        ("2026-12-12 14:07:59", 15, (0, 0), "2026-12-12 14:00"),
        ("2026-12-12 14:22:00", 30, (0, 0), "2026-12-12 14:00"),
        ("2026-12-12 14:30:00", 30, (0, 0), "2026-12-12 14:30"),
        ("2026-12-12 14:59:59", 60, (0, 0), "2026-12-12 14:00"),
        ("2026-12-12 02:10:00", 180, (1, 0), "2026-12-12 01:00"),
        ("2026-12-12 00:30:00", 180, (1, 0), "2026-12-11 22:00"),
        ("2026-12-12 09:10:00", 120, (8, 0), "2026-12-12 08:00"),
        ("", 30, (0, 0), ""),
        ("2026-12-12 14:00:00", 0, (0, 0), ""),
    ],
)
def test_period_key_uses_utc_blocks(ts, minutes, anchor, expected):
    assert period_key(ts, minutes, anchor) == expected


@pytest.mark.parametrize(
    "plugin, expected, moment",
    [
        (
            "john_moyle_field_day",
            "2026-12-12 01:00",
            datetime.datetime(2026, 12, 12, 2, 10),
        ),
        (
            "trans_tasman",
            "2026-12-12 08:00",
            datetime.datetime(2026, 12, 12, 9, 10),
        ),
    ],
)
def test_period_dupe_uses_now_without_a_contact_timestamp(
    monkeypatch, plugin, expected, moment
):
    module = importlib.import_module(f"not1mm.plugins.{plugin}")
    monkeypatch.setattr(module, "contest_time", lambda parent: moment)
    seen = {}

    class FakeDatabase:
        current_contest = 1

        def exec_sql(self, query, params=()):
            seen["params"] = params
            return {"isdupe": False}

    parent = SimpleNamespace(
        database=FakeDatabase(),
        pref={"contest": "1"},
        radio_state={"mode": "CW"},
        contact={},
    )
    contest = module.Contest(parent)

    result = contest.specific_contest_check_dupe(
        "DL1ABC", contact={"Band": 7.0, "Mode": "CW"}
    )

    assert result == {"isdupe": False}
    assert seen["params"][3] == expected


def test_period_dupe_check_passes_the_contact_context():
    database = SimpleNamespace(
        check_dupe_on_period_mode=lambda call, band, mode, period: {
            "isdupe": True,
            "seen": (call, band, mode, period),
        }
    )
    parent = SimpleNamespace(
        database=database,
        contact={},
        radio_state={},
        contest_settings={},
    )
    contact = {"Band": 14.0, "Mode": "CW", "TS": "2026-12-12 14:22:00"}

    result = period_dupe_check(parent, "DL1ABC", 30, contact=contact)

    assert result["seen"] == ("DL1ABC", 14.0, "CW", "2026-12-12 14:00")


def test_is_dupe_honours_dupe_type(headless, monkeypatch):
    """DupeType 1/2/3/4 answer all bands / per band / per band+mode / never."""
    harness = loaded("cq_wpx_cw/K6GTE", headless, monkeypatch)
    contest = harness.contest
    first = harness.database.fetch_all_contacts_asc()[0]
    call, band, mode = first["Call"], first["Band"], first["Mode"]

    contest.DupeType = 1
    assert contest.is_dupe(call, band + 1, "SSB") is True
    contest.DupeType = 2
    assert contest.is_dupe(call, band, "SSB") is True
    assert contest.is_dupe(call, band + 1, mode) is False
    contest.DupeType = 3
    assert contest.is_dupe(call, band, mode) is True
    assert contest.is_dupe(call, band, "SSB") is False
    # The bandmap stores Cabrillo codes, so the check accepts them too.
    assert contest.is_dupe(call, band, "CW") is True
    assert contest.is_dupe(call, band, "PH") is False
    assert contest.is_dupe(call, band, "DG") is False
    contest.DupeType = 4
    assert contest.is_dupe(call, band, mode) is False


def test_calc_score_is_points_times_mults(headless, monkeypatch):
    """The base's score is the log's points, times the declared multipliers."""
    harness = loaded("cq_wpx_cw/K6GTE", headless, monkeypatch)
    contest = harness.contest
    points = harness.database.fetch_points()["Points"]
    assert contest.calc_score() == points * contest.show_mults()


def test_prefill_sent_exchange(headless, monkeypatch):
    """The configured exchange wins; the declared default is the fallback.

    ``process_macro`` is stubbed: the real one lives on the main window and
    expands the serial and the macros, which the base hook hands its template
    to.  The stub also records the ``cut`` flag, since the logged form must not
    carry CW cut numbers.
    """
    harness = loaded("ok1wc/K6GTE", headless, monkeypatch)
    contest = harness.contest
    contest.DefaultContestExchange = "#"
    seen = {}

    def fake_macro(text, cut=True):
        seen["cut"] = cut
        return text.replace("#", "007")

    harness.process_macro = fake_macro

    harness.contest_settings["SentExchange"] = "MIKE CA"
    assert contest.prefill_contact("K5ABC", 14.0, "CW", {}, entry=harness.entry) == {
        "SentNr": "MIKE CA"
    }

    harness.contest_settings["SentExchange"] = ""
    assert contest.prefill_contact("K5ABC", 14.0, "CW", {}, entry=harness.entry) == {
        "SentNr": "007"
    }
    assert seen["cut"] is False, "the prefill asks for the logged form"


def test_fixed_sent_exchange_is_uppercase_unless_a_serial_box_exists():
    contest = ContestBase(SimpleNamespace(contest_settings={"SentExchange": "mike ca"}))
    contact = {}
    contest.fill_fixed_sent_exchange(contact, SimpleNamespace(fields=SimpleNamespace()))
    assert contact["SentNr"] == "MIKE CA"

    serial = {"SentNr": "007"}
    contest.fill_fixed_sent_exchange(
        serial, SimpleNamespace(fields=SimpleNamespace(SntNrText=object()))
    )
    assert serial["SentNr"] == "007"


def test_fixtures_stay_within_the_declared_bands(headless, monkeypatch):
    """A contest that declares its bands must not be handed a log off them."""
    checked = 0
    for case in CASES.values():
        bands = getattr(contest_metadata(case.contest), "Bands", ())
        if not bands:
            continue  # the contest does not declare its bands
        home = headless / f"bands-{case.contest}-{case.name}"
        home.mkdir(parents=True, exist_ok=True)
        harness = ContestHarness(case.contest, case, home, monkeypatch)
        plugin_common.import_adif(harness)
        used = {
            contact.get("Band") for contact in harness.database.fetch_all_contacts_asc()
        }
        assert used <= set(
            bands
        ), f"{case.id}: bands {sorted(used - set(bands))} are not declared"
        checked += 1
    assert checked >= 5, "the contests that declare bands should have been checked"
