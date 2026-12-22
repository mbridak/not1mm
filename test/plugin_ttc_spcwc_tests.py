"""The TTC plugin: the 15-minute stages, the serial and the unique calls.

The corpus in ``not1mm/contest/ttc_spcwc/`` pins the generated numbers; this
pins the rules behind them -- that a repeat is a dupe only inside its stage and
band, that the sent serial box is the running serial, and that a call worked on
two bands is still one multiplier.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from not1mm.lib import plugin_common
from not1mm.lib.contest import load_contest

from contest_harness import (
    ContestHarness,
    DummyProgress,
    FakeFields,
    discover_cases,
)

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


@pytest.fixture
def harness(headless, monkeypatch):
    """The fixture log imported and scored, in its own directory."""
    case = CASES["ttc_spcwc/K6GTE"]
    home = headless / case.id
    home.mkdir(parents=True, exist_ok=True)
    harness = ContestHarness(case.contest, case, home, monkeypatch)
    plugin_common.import_adif(harness)
    harness.score_log()
    return harness


def test_the_contest_declares_its_rules():
    contest = load_contest("ttc_spcwc", None)
    assert contest.DisplayName == "TTC - Tuesday's Telegraphy Contest"
    assert contest.CabrilloName == "TTC-SPCWC"
    assert contest.BaseName == "ttc_spcwc"
    assert contest.Mode == "CW"
    assert contest.Bands == (3.5, 7.0)
    assert contest.DupeType == 5
    assert contest.PeriodMinutes == 15
    assert contest.PointsPerContact == 1
    assert list(contest._mult_slots()) == [(1, "Calls", "CallSign", ())]


@pytest.mark.parametrize(
    "call,band,ts,expected",
    [
        # SP1ABC on 80m in the 19:30 stage: the 19:30 and 19:40 rows are there.
        ("SP1ABC", 3.5, "2026-12-15 19:42:00", True),
        # SP2DEF on 80m was worked at 19:35, an earlier stage.
        ("SP2DEF", 3.5, "2026-12-15 19:50:00", False),
        # SP1ABC on 40m only exists from 19:50 on.
        ("SP1ABC", 7.0, "2026-12-15 19:42:00", False),
        # A station not in the log at all is not a dupe.
        ("OK1ABC", 3.5, "2026-12-15 19:42:00", False),
    ],
)
def test_a_dupe_is_the_same_stage_and_band(harness, call, band, ts, expected):
    contact = {"Call": call, "Band": band, "Mode": "CW", "TS": ts}
    assert harness.contest.is_dupe(call, band, "CW", contact=contact) is expected


def test_each_contact_records_its_stage(harness):
    stages = [
        contact.get("MiscText") for contact in harness.database.fetch_all_contacts_asc()
    ]
    assert stages == [
        "2026-12-15 19:30",
        "2026-12-15 19:30",
        "2026-12-15 19:30",
        "2026-12-15 19:45",
        "2026-12-15 19:45",
        "2026-12-15 19:45",
        "2026-12-15 20:00",
        "2026-12-15 20:00",
        "2026-12-15 20:00",
        "2026-12-15 20:15",
    ]


def test_a_stage_dupe_scores_nothing(harness):
    points = [
        contact.get("Points") for contact in harness.database.fetch_all_contacts_asc()
    ]
    assert points == [1, 1, 0, 1, 1, 1, 1, 1, 0, 1]
    assert harness.dupes == 2


def test_the_first_contact_of_each_call_is_the_multiplier(harness):
    marks = [
        contact.get("IsMultiplier1")
        for contact in harness.database.fetch_all_contacts_asc()
    ]
    assert marks == [1, 1, 0, 0, 1, 0, 0, 0, 0, 1]


def test_a_call_worked_on_both_bands_is_one_multiplier(harness):
    """SP1ABC is in the log on 80m and 40m and still counts once."""
    contest = harness.contest
    by_band = {
        contact["Band"]: contact
        for contact in harness.database.fetch_all_contacts_asc()
        if contact["Call"] == "SP1ABC"
    }
    assert set(by_band) == {3.5, 7.0}
    assert contest.mult_value(1, by_band[3.5]) == "SP1ABC"
    assert contest.mult_value(1, by_band[7.0]) == "SP1ABC"
    assert contest.show_mults() == 4


def test_the_score_is_valid_qsos_times_calls(harness):
    contest = harness.contest
    assert contest.show_qso() == 8
    assert contest.show_mults() == 4
    assert contest.calc_score() == 32
    assert contest.get_mults() == {"state": 4}


def test_logging_writes_the_stage_and_the_boxes(harness):
    """The live path: boxes to columns, plus the stage the contact belongs to."""
    fields = FakeFields(harness)
    fields.configure(harness.contest.entry_boxes())
    harness.fields = fields
    fields.SntNrText.setText("011")
    fields.RcvNrText.setText("005")
    harness.contact = {"TS": "2026-12-15 20:20:00"}
    harness.contest.set_contact_vars(harness.contact, harness.fields)
    assert harness.contact["MiscText"] == "2026-12-15 20:15"
    assert harness.contact["SentNr"] == "011"
    assert harness.contact["NR"] == "005"


def test_the_cabrillo_serial_is_three_digits(harness):
    contact = harness.database.fetch_all_contacts_asc()[0]
    assert harness.contest.cabrillo_qso_line(contact) == (
        "QSO:  3525 CW 2026-12-15 1930 K6GTE         599 001    "
        "SP1ABC        599 001   "
    )
