"""Tests for the CQ World-Wide RTTY DX Contest plugin.

Reference:
  https://cqwwrtty.com/rules.htm  (IV.C, the three multipliers)
  https://cqwwrtty.com/cabrillo.htm  (zone + QTH, ``DX`` outside W/VE)
"""

from pathlib import Path
from types import SimpleNamespace

import pytest

from contest_harness import ContestHarness, DummyProgress, EntryFacade, discover_cases

from not1mm.lib import contact_info, plugin_common
from not1mm.lib.contest import load_contest


def _mark(contest, contact):
    info = contact_info.ContactInfo(
        call=contact.get("Call", ""),
        mults=contest.contact_mults(contact),
    )
    contest.mark_multipliers(contact, info)


def _contest():
    return load_contest("cq_ww_rtty", None)


# -- the declaration --------------------------------------------------------


def test_the_multiplier_slots_are_zone_country_qth():
    """The rules list the multipliers as zone, country and W/VE QTH."""
    contest = _contest()
    assert [(name, key) for _, name, key, _ in contest._mult_slots()] == [
        ("CQ Zone", "CQZONE"),
        ("Country", "CountryPrefix"),
        ("State/VE area", "Exchange"),
    ]


# -- the multiplier values --------------------------------------------------


def test_each_slot_reads_its_own_column():
    contest = _contest()
    contact = {
        "Call": "W1AW",
        "CountryPrefix": "K",
        "ZN": "5",
        "Exchange1": "CT",
    }
    assert [contest.mult_value(slot, contact) for slot in (1, 2, 3)] == [
        "5",
        "K",
        "CT",
    ]


@pytest.mark.parametrize("qth", ["", "DX", "AK", "HI"])
def test_states_that_are_not_qth_multipliers(qth):
    """Alaska and Hawaii are country multipliers only; ``DX`` is no QTH."""
    contest = _contest()
    contact = {"Call": "W1AW", "CountryPrefix": "K", "ZN": "5", "Exchange1": qth}
    assert contest.mult_value(3, contact) is None


def test_a_maritime_mobile_is_only_a_zone_multiplier():
    contest = _contest()
    contact = {
        "Call": "K5ABC/MM",
        "CountryPrefix": "K",
        "ZN": "5",
        "Exchange1": "CT",
    }
    assert contest.mult_value(1, contact) == "5"
    assert contest.mult_value(2, contact) is None


# -- the prefill ------------------------------------------------------------


def test_prefill_offers_the_previous_zone_and_qth():
    contest = _contest()
    fields = {"Call": "W1AW", "CountryPrefix": "K", "ZN": "5", "Exchange1": "CT"}
    assert contest.prefill_contact("W1AW", fields=fields) == {
        "Exchange1Text": "5",
        "SectText": "CT",
    }


def test_prefill_falls_back_to_the_call_history_state():
    contest = _contest()
    fields = {"Call": "W1AW", "CountryPrefix": "K", "ZN": 5, "State": "ct"}
    assert contest.prefill_contact("W1AW", fields=fields) == {
        "Exchange1Text": "5",
        "SectText": "CT",
    }


@pytest.mark.parametrize(
    "country, exchange",
    [
        ("DL", ""),  # outside W/VE: no QTH box at all
        ("KL", "AK"),  # Alaska is a country multiplier only
        ("K", "DX"),  # a legacy DX placeholder is not offered
    ],
)
def test_prefill_leaves_the_qth_box_blank(country, exchange):
    contest = _contest()
    fields = {"CountryPrefix": country, "ZN": "5", "Exchange1": exchange}
    assert contest.prefill_contact("W1AW", fields=fields) == {
        "Exchange1Text": "5",
        "SectText": "",
    }


class _Edit:
    def __init__(self, text):
        self._text = text

    def text(self):
        return self._text


def test_a_dx_contact_logs_no_qth():
    """A station outside W/VE has no QTH; the Cabrillo writes the DX."""
    contest = _contest()
    contest.parent = SimpleNamespace(
        fields=SimpleNamespace(
            SNTText=_Edit("599"),
            RCVText=_Edit("599"),
            Exchange1Text=_Edit("15"),
            SectText=_Edit(""),
        ),
        contact={},
        database=SimpleNamespace(mult_key_exists=lambda *a, **k: {"count": 1}),
        contest_settings={"SentExchange": "14"},
    )
    entry = SimpleNamespace(fields=contest.parent.fields)
    contest.set_contact_vars(contest.parent.contact, entry)
    contest.fill_fixed_sent_exchange(contest.parent.contact, entry)
    assert contest.parent.contact["ZN"] == "15"
    assert contest.parent.contact["Exchange1"] == ""
    assert contest.parent.contact["SentNr"] == "14 DX"


def test_a_wve_contact_logs_its_qth():
    contest = _contest()
    contest.parent = SimpleNamespace(
        fields=SimpleNamespace(
            SNTText=_Edit("599"),
            RCVText=_Edit("599"),
            Exchange1Text=_Edit("5"),
            SectText=_Edit("CT"),
        ),
        contact={},
        database=SimpleNamespace(mult_key_exists=lambda *a, **k: {"count": 1}),
        contest_settings={"SentExchange": "5 CA"},
    )
    entry = SimpleNamespace(fields=contest.parent.fields)
    contest.set_contact_vars(contest.parent.contact, entry)
    contest.fill_fixed_sent_exchange(contest.parent.contact, entry)
    assert contest.parent.contact["Exchange1"] == "CT"
    assert contest.parent.contact["SentNr"] == "5 CA"


# -- the corpus case --------------------------------------------------------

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
def k6gte(headless, monkeypatch):
    case = CASES["cq_ww_rtty/K6GTE"]
    home = headless / f"{case.contest}-{case.name}"
    home.mkdir(parents=True, exist_ok=True)
    harness = ContestHarness(case.contest, case, home, monkeypatch)
    plugin_common.import_adif(harness)
    harness.score_log()
    return harness


def test_get_mults_reports_the_three_types(k6gte):
    assert k6gte.contest.get_mults() == {"zone": 8, "country": 8, "state": 2}


def test_show_mults_sums_all_three(k6gte):
    assert k6gte.contest.show_mults() == 18


def test_log_info_prepares_the_three_marks_in_display_order():
    """The list is ready for a real display reorder: ZN M1 M2 Exchange1 M3."""
    log_info = _contest().LogInfo
    order = [name for name in log_info if name in ("ZN", "M1", "M2", "Exchange1", "M3")]
    assert order == ["ZN", "M1", "M2", "Exchange1", "M3"]


def test_set_contact_vars_marks_the_three_multipliers(k6gte):
    k6gte.contact = {
        "Call": "K9ABC",
        "Band": 3.5,
        "Mode": "RTTY",
        "CountryPrefix": "K",
    }
    k6gte.fields.SNTText.setText("599")
    k6gte.fields.RCVText.setText("599")
    k6gte.fields.Exchange1Text.setText("4")
    k6gte.fields.SectText.setText("mn")
    k6gte.contest.set_contact_vars(k6gte.contact, k6gte.entry)
    _mark(k6gte.contest, k6gte.contact)
    assert k6gte.contact["Exchange1"] == "MN"
    assert [k6gte.contact[f"IsMultiplier{i}"] for i in (1, 2, 3)] == [1, 1, 1]


def test_outside_wve_only_the_zone_and_country_are_marked(k6gte):
    k6gte.contact = {
        "Call": "DL9ABC",
        "Band": 3.5,
        "Mode": "RTTY",
        "CountryPrefix": "DL",
    }
    k6gte.fields.SNTText.setText("599")
    k6gte.fields.RCVText.setText("599")
    k6gte.fields.Exchange1Text.setText("14")
    k6gte.fields.SectText.setText("")
    k6gte.contest.set_contact_vars(k6gte.contact, k6gte.entry)
    _mark(k6gte.contest, k6gte.contact)
    assert k6gte.contact["Exchange1"] == ""
    assert [k6gte.contact[f"IsMultiplier{i}"] for i in (1, 2, 3)] == [1, 1, 0]


def test_a_spot_does_not_take_the_zone_for_a_qth(k6gte):
    """The zone box is N1MM's Exchange1Text; it must not score as a QTH."""
    info = contact_info.build(
        k6gte,
        k6gte.contest,
        "DL9ABC",
        band=14.0,
        mode="RTTY",
    )
    assert [mult.name for mult in info.mults] == [
        "CQ Zone",
        "Country",
        "State/VE area",
    ]
    values = [None if mult.value is None else str(mult.value) for mult in info.mults]
    assert values == ["14", "DL", None]


def test_a_previous_wrong_zone_is_flagged_orange(k6gte):
    """The recalled zone differs from cty.dat, so CQ WW RTTY marks it disputed."""
    k6gte.database.exec_sql_insert(
        "dxlog",
        {
            "TS": "2026-01-03 12:00:00",
            "Call": "DL1ABC",
            "Run1Run2": 0,
            "ContestNR": k6gte.pref["contest"],
            "Band": 14.0,
            "Mode": "RTTY",
            "ZN": 5,
            "Exchange1": "",
        },
    )
    info = contact_info.build(
        k6gte,
        k6gte.contest,
        "DL1ABC",
        band=14.0,
        mode="RTTY",
    )
    assert info.prefill["Exchange1Text"] == "5"
    assert info.mismatched == frozenset({"Exchange1Text"})


def test_a_previous_qso_prefills_its_zone_and_its_qth(k6gte):
    info = contact_info.build(
        k6gte,
        k6gte.contest,
        "N0AX",
        band=14.0,
        mode="RTTY",
    )
    assert info.prefill == {"Exchange1Text": "4", "SectText": "MN"}
    values = [None if mult.value is None else str(mult.value) for mult in info.mults]
    assert values == ["4", "K", "MN"]
