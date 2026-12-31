"""The contest's answer about a call: where it is, and what it is worth.

``contact_info()`` is what the call field, the rotator and (later) the bandmap
ask.  It recalls the fields -- from a previous QSO, the call history and
cty.dat -- and then asks the contest's own rules about the dupe and the
multipliers.
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from not1mm.lib import contact_info, plugin_common
from not1mm.lib.contact_info import ContactInfo, MultInfo, bearing_to
from not1mm.lib.contest import ContestBase, load_contest

from contest_harness import ContestHarness, DummyProgress, discover_cases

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


def loaded(case_id, headless, monkeypatch, **pref):
    """A harness with the fixture imported and scored, in its own directory."""
    case = CASES[case_id]
    home = headless / f"{case.contest}-{case.name}"
    home.mkdir(parents=True, exist_ok=True)
    harness = ContestHarness(case.contest, case, home, monkeypatch)
    harness.pref.update(pref)
    plugin_common.import_adif(harness)
    harness.score_log()
    return harness


def _insert_previous_qso(harness, call, **values):
    """Add a logged contact, so recall has a previous QSO to find."""
    row = {
        "TS": "2026-01-03 12:00:00",
        "Call": call,
        "Run1Run2": 0,
        "ContestNR": harness.pref["contest"],
        "Band": 14.0,
        "Mode": "CW",
    }
    row.update(values)
    harness.database.exec_sql_insert("dxlog", row)


def test_bearing_prefers_a_real_grid():
    """A grid gives the bearing; without one the entity centre does."""
    beam, kilometers = bearing_to("FN31", "JO01")
    assert 0 <= beam < 360
    assert kilometers > 4000
    centre, _ = bearing_to("FN31", "", 51.5, -0.1)
    assert 0 <= centre < 360
    assert bearing_to("", "JO01") == (None, None)
    assert bearing_to("FN31", "", None, None) == (None, None)


def test_contact_info_for_declared_mults(headless, monkeypatch):
    """A declared multiplier is answered from the call alone."""
    contest = loaded("cq_wpx_cw/K6GTE", headless, monkeypatch).contest
    info = contest.contact_info("K5ABC", band=14.0, mode="CW")
    assert isinstance(info, ContactInfo)
    assert (info.prefix, info.continent) == ("K", "NA")
    assert info.beam is not None
    assert info.is_dupe is False
    assert info.mults == (
        MultInfo(name="WPXPrefix", type="wpxprefix", value="K5", is_new=True),
    )


def test_contact_info_from_the_callsign_for_ok1wc(headless, monkeypatch):
    """OK1WC's multiplier is the last letter of the callsign."""
    contest = loaded("ok1wc/K6GTE", headless, monkeypatch).contest
    info = contest.contact_info("OK2ABC", band=7.0, mode="CW")
    assert info.mults[0].value == "C"
    assert info.mults[0].type == "wpxprefix"


def test_build_carries_the_points(headless, monkeypatch):
    """The same ContactInfo carries what the contact scores.

    A dupe is not scored: the points are zero without asking the rule, which
    is why a contact that scores is never a dupe.
    """
    harness = loaded("ok1wc/K6GTE", headless, monkeypatch)
    info = harness.contest.contact_info("K5ABC", band=14.0, mode="CW")
    assert info.is_dupe is False
    assert info.points == 1

    existing = harness.database.fetch_all_contacts_asc()[0]
    dupe = harness.contest.contact_info(
        existing["Call"], band=existing["Band"], mode=existing["Mode"]
    )
    assert dupe.is_dupe is True
    assert dupe.points == 0


def test_contact_info_knows_a_dupe(headless, monkeypatch):
    """A call already in the log is a dupe on the band it was worked on."""
    harness = loaded("ok1wc/K6GTE", headless, monkeypatch)
    existing = harness.database.fetch_all_contacts_asc()[0]
    info = harness.contest.contact_info(
        existing["Call"], band=existing["Band"], mode=existing["Mode"]
    )
    assert info.is_dupe is True


def test_an_unknown_prefix_still_answers_a_call_multiplier(headless, monkeypatch):
    """A call with no cty match can still have a call-derived multiplier."""
    contest = loaded("ok1wc/K6GTE", headless, monkeypatch).contest
    info = contest.contact_info("BB0B", band=7.0, mode="CW")
    assert info.prefix == ""
    assert info.mults[0].value == "B"


def test_a_previous_zone_that_disagrees_with_cty_is_flagged():
    """A recalled zone that no longer matches the prediction is disputed."""
    fields = {"_previous": {"ZN": "14"}, "_history": {}, "CQZone": 15}
    assert contact_info._prefill_mismatches({"Exchange1": "14"}, fields, "CQ") == {
        "Exchange1"
    }


def test_a_previous_zone_that_matches_cty_is_not_flagged():
    fields = {"_previous": {"ZN": "14"}, "_history": {}, "CQZone": 14}
    assert contact_info._prefill_mismatches({"Exchange1": "14"}, fields, "CQ") == set()


def test_a_box_named_prefill_uses_the_column_conflict_rule():
    """CQ WW RTTY's Exchange1Text zone is still checked like Exchange1."""
    fields = {"_previous": {"ZN": "14"}, "_history": {}, "CQZone": 15}
    assert contact_info._prefill_mismatches({"Exchange1Text": "14"}, fields, "CQ") == {
        "Exchange1Text"
    }


def test_prefill_box_column_map_matches_field_specs():
    from not1mm.lib.fields import FIELD_SPECS

    assert contact_info._PREFILL_BOX_COLUMNS == {
        name: spec.column for name, spec in FIELD_SPECS.items()
    }


def test_a_previous_locator_that_disagrees_with_call_history_is_flagged():
    fields = {
        "_previous": {"Exchange1": "JO01"},
        "_history": {"Loc1": "JO02"},
    }
    assert contact_info._prefill_mismatches({"Exchange1": "JO01"}, fields, "CQ") == {
        "Exchange1"
    }


def test_a_previous_nr_that_disagrees_with_call_history_is_flagged():
    fields = {"_previous": {"NR": "123"}, "_history": {"Exch1": "124"}}
    assert contact_info._prefill_mismatches({"NR": "123"}, fields, "CQ") == {"NR"}

    fields["_history"]["Exch1"] = "123"
    assert contact_info._prefill_mismatches({"NR": "123"}, fields, "CQ") == set()


def test_a_worked_multiplier_is_not_new_on_that_band(headless, monkeypatch):
    """The multiplier query gets the band, and a band name is accepted."""
    harness = loaded("ok1wc/K6GTE", headless, monkeypatch)
    info = harness.contest.contact_info("OK2ABC", band="80m", mode="CW")
    assert info.is_dupe is True
    assert info.mults[0].value == "C"
    assert info.mults[0].is_new is False


def test_an_unworked_multiplier_is_new(headless, monkeypatch):
    """A different last letter is a new multiplier on the same band."""
    harness = loaded("ok1wc/K6GTE", headless, monkeypatch)
    info = harness.contest.contact_info("OK2XYZ", band="80m", mode="CW")
    assert info.mults[0].value == "Z"
    assert info.mults[0].is_new is True


def test_a_contact_dict_supplies_the_band_and_mode(headless, monkeypatch):
    """A spot's Band/Mode are used, without being written back into it."""
    harness = loaded("ok1wc/K6GTE", headless, monkeypatch)
    spot = {"Call": "OK2ABC", "Band": "80m", "Mode": "CW"}
    info = contact_info.build(harness, harness.contest, "OK2ABC", contact=spot)
    assert info.is_dupe is True
    assert info.mults[0].is_new is False
    assert spot == {"Call": "OK2ABC", "Band": "80m", "Mode": "CW"}


def test_zone_follows_the_zone_type(headless, monkeypatch):
    """ZoneType picks which zone the contest exchanges (UDC)."""
    iaru = loaded("iaru_hf/K6GTE", headless, monkeypatch).contest
    info = iaru.contact_info("JA1ABC", band=14.0, mode="CW")
    assert info.zone == info.itu_zone
    assert info.zone != info.cq_zone

    cq = loaded("cq_ww_cw/K6GTE", headless, monkeypatch).contest
    info = cq.contact_info("K5ABC", band=14.0, mode="CW")
    assert info.zone == info.cq_zone


def test_cq_ww_prefills_its_numeric_zone(headless, monkeypatch):
    """A numeric CQ zone is the exchange, not a serial to be suppressed."""
    harness = loaded("cq_ww_cw/K6GTE", headless, monkeypatch)
    info = harness.contest.contact_info("DL1ABC", band=14.0, mode="CW")
    assert info.zone == 14
    assert info.prefill == {"Exchange1": "14"}
    assert info.mismatched == frozenset()


def test_iaru_prefills_its_numeric_itu_zone(headless, monkeypatch):
    """IARU exchanges the ITU zone, which is also numeric and stable."""
    harness = loaded("iaru_hf/K6GTE", headless, monkeypatch)
    info = harness.contest.contact_info("JA1ABC", band=14.0, mode="CW")
    assert info.zone == info.itu_zone == 45
    assert info.prefill == {"Exchange1": "45"}
    assert info.mismatched == frozenset()


def test_contest_without_mults_declares_none(headless, monkeypatch):
    """A contest that declares no multipliers answers the country and no mults."""
    contest = loaded("randomgram/K6GTE", headless, monkeypatch).contest
    info = contest.contact_info("K5ABC", band=14.0, mode="CW")
    assert info.prefix == "K"
    assert info.mults == ()


def test_call_history_supplies_a_grid(headless, monkeypatch):
    """The recalled grid is used for the bearing when there is one."""
    harness = loaded("cq_wpx_cw/K6GTE", headless, monkeypatch, use_call_history=True)
    harness.database.exec_sql_insert(
        "CALLHISTORY",
        {"Call": "K5ABC", "Loc1": "EM12", "Sect": "NTX", "Exch1": "5"},
    )
    info = harness.contest.contact_info("K5ABC", band=14.0, mode="CW")
    assert info.grid == "EM12"
    assert info.beam is not None


def test_call_history_supplies_nr_and_exchange1(headless, monkeypatch):
    """The call-history Exch1 value is available under both exchange names."""
    harness = loaded("cq_wpx_cw/K6GTE", headless, monkeypatch, use_call_history=True)
    harness.database.exec_sql_insert(
        "CALLHISTORY",
        {"Call": "K5ABC", "Exch1": "5"},
    )
    fields = contact_info.recall(harness, "K5ABC", "CQ", 14.0, "CW")
    assert fields["NR"] == "5"
    assert fields["Exchange1"] == "5"


def test_a_previous_qso_wins_over_call_history(headless, monkeypatch):
    """The last same-contest QSO is more specific than the history file."""
    harness = loaded("cq_wpx_cw/K6GTE", headless, monkeypatch, use_call_history=True)
    harness.database.exec_sql_insert(
        "CALLHISTORY", {"Call": "K5ABC", "Sect": "STX", "Exch1": "222"}
    )
    _insert_previous_qso(harness, "K5ABC", Sect="NTX", NR=111, Exchange1="111")

    fields = contact_info.recall(harness, "K5ABC", "CQ", 14.0, "CW")
    assert fields["Sect"] == "NTX"
    assert str(fields["NR"]) == "111"
    assert fields["_previous"]["Sect"] == "NTX"
    assert fields["_history"]["Sect"] == "STX"


def test_call_history_is_used_without_a_previous_qso(headless, monkeypatch):
    harness = loaded("cq_wpx_cw/K6GTE", headless, monkeypatch, use_call_history=True)
    harness.database.exec_sql_insert(
        "CALLHISTORY", {"Call": "K5ABC", "Sect": "STX", "Exch1": "222"}
    )

    fields = contact_info.recall(harness, "K5ABC", "CQ", 14.0, "CW")
    assert fields["Sect"] == "STX"
    assert str(fields["NR"]) == "222"
    assert fields["_previous"] == {}


def test_cty_is_the_last_resort(headless, monkeypatch):
    harness = loaded("cq_wpx_cw/K6GTE", headless, monkeypatch, use_call_history=True)
    fields = contact_info.recall(harness, "K5ABC", "CQ", 14.0, "CW")
    assert fields["CountryPrefix"] == "K"
    assert fields["CQZone"] == 4
    assert fields["_history"] == {}


def test_build_without_a_contest(headless, monkeypatch):
    """With no contest loaded there is still the country and the bearing."""
    harness = loaded("cq_wpx_cw/K6GTE", headless, monkeypatch)
    info = contact_info.build(harness, None, "K5ABC", band=14.0, mode="CW")
    assert info.prefix == "K"
    assert info.beam is not None
    assert info.is_dupe is False
    assert info.mults == ()


def test_new_contact_info_fields_default_to_empty(headless, monkeypatch):
    """Validity and prefill start empty until a contest supplies them."""
    contest = loaded("ok1wc/K6GTE", headless, monkeypatch).contest
    info = contest.contact_info("K5ABC", band=14.0, mode="CW")
    assert info.is_dupe is False
    assert info.is_invalid is False
    assert info.reason == ""
    assert info.prefill == {}
    assert info.mismatched == frozenset()


def test_the_base_validity_hook_is_empty(headless, monkeypatch):
    contest = loaded("ok1wc/K6GTE", headless, monkeypatch).contest
    assert contest.contact_is_invalid("K5ABC", 14.0, "CW", {}) == (False, "")


def test_the_base_prefill_is_empty_without_an_exchange(headless, monkeypatch):
    harness = loaded("ok1wc/K6GTE", headless, monkeypatch)
    harness.contest_settings["SentExchange"] = ""
    harness.contest.DefaultContestExchange = ""
    assert (
        harness.contest.prefill_contact("K5ABC", 14.0, "CW", {}, entry=harness.entry)
        == {}
    )


def test_the_base_prefill_expands_the_configured_exchange(headless, monkeypatch):
    harness = loaded("ok1wc/K6GTE", headless, monkeypatch)
    harness.contest_settings["SentExchange"] = "5NN #"
    seen = {}

    def process_macro(macro, cut=True):
        seen["macro"] = macro
        seen["cut"] = cut
        return "5NN 001"

    monkeypatch.setattr(harness, "process_macro", process_macro)
    assert harness.contest.prefill_contact(
        "K5ABC", 14.0, "CW", {}, entry=harness.entry
    ) == {"SentNr": "5NN 001"}
    assert seen == {"macro": "5NN #", "cut": False}


def test_the_base_prefill_uses_the_contest_default(headless, monkeypatch):
    harness = loaded("ok1wc/K6GTE", headless, monkeypatch)
    harness.contest_settings["SentExchange"] = ""
    harness.contest.DefaultContestExchange = "599"
    monkeypatch.setattr(harness, "process_macro", lambda macro, cut=True: macro)
    assert harness.contest.prefill_contact(
        "K5ABC", 14.0, "CW", {}, entry=harness.entry
    ) == {"SentNr": "599"}


def test_the_base_prefill_expands_the_next_serial(headless, monkeypatch):
    """A "#" exchange resolves to the sent serial the logger will use."""
    harness = loaded("ok1wc/K6GTE", headless, monkeypatch)
    harness.contest_settings["SentExchange"] = "#"
    harness.current_sn = 7
    monkeypatch.setattr(
        harness,
        "process_macro",
        lambda macro, cut=True: macro.replace(
            "#", harness.contest.sent_serial(harness.entry)
        ),
    )
    assert harness.contest.prefill_contact(
        "K5ABC", 14.0, "CW", {}, entry=harness.entry
    ) == {"SentNr": "007"}


def test_a_fixed_exchange_is_offered_unchanged(headless, monkeypatch):
    """A fixed exchange (CQ 160's state) needs no serial handling."""
    harness = loaded("cq_160_cw/K6GTE", headless, monkeypatch)
    monkeypatch.setattr(harness, "process_macro", lambda macro, cut=True: macro)
    assert harness.contest.prefill_contact(
        "K5ABC", 1.8, "CW", {}, entry=harness.entry
    ) == {"SentNr": "TX"}


def test_build_collects_the_base_prefill(headless, monkeypatch):
    """build() carries the base sent-exchange value in ContactInfo.prefill."""
    harness = loaded("ok1wc/K6GTE", headless, monkeypatch)
    harness.contest_settings["SentExchange"] = "5NN #"
    monkeypatch.setattr(harness, "process_macro", lambda macro, cut=True: "5NN 001")
    info = harness.contest.contact_info(
        "K5ABC", band=14.0, mode="CW", entry=harness.entry
    )
    assert info.prefill == {"SentNr": "5NN 001"}


def test_build_runs_prefill_then_validity(headless, monkeypatch):
    """The hook sees recalled fields, and validity sees the merged prefill."""
    harness = loaded("randomgram/K6GTE", headless, monkeypatch)
    contest = harness.contest
    seen = {}

    def prefill(call, band, mode, fields, entry=None):
        seen["prefix"] = fields.get("CountryPrefix")
        seen["entry"] = entry
        return {"SNT": "599"}

    def validity(call, band, mode, fields, is_dupe=False):
        seen["snt"] = fields.get("SNT")
        seen["is_dupe"] = is_dupe
        return True, "not allowed"

    monkeypatch.setattr(contest, "prefill_contact", prefill)
    monkeypatch.setattr(contest, "contact_is_invalid", validity)
    info = contest.contact_info("K5ABC", band=14.0, mode="CW", entry=harness.entry)
    assert seen["prefix"] == "K"
    assert seen["entry"] is harness.entry
    assert seen["snt"] == "599"
    assert seen["is_dupe"] is False
    assert info.prefill == {"SNT": "599"}
    assert info.is_invalid is True
    assert info.reason == "not allowed"


@pytest.mark.parametrize("plugin", ["wag", "darc_xmas", "darc_schwaben"])
def test_wag_and_darc_offer_a_previous_fixed_code(plugin):
    """Recalled NR in a declared RcvNr box needs no HistoryPrefill map."""
    contest = load_contest(
        plugin,
        SimpleNamespace(
            contest_settings={}, process_macro=lambda macro, cut=True: macro
        ),
    )
    assert contest.HistoryPrefill == {}
    prefill = contact_info._contest_prefill(
        contest, "DL1ABC", 3.5, "CW", {"NR": "L16"}, None
    )
    assert prefill["NR"] == "L16"


@pytest.mark.parametrize("plugin", ["wag", "darc_xmas", "darc_schwaben"])
def test_wag_and_darc_do_not_offer_an_absent_fixed_code(plugin):
    contest = load_contest(
        plugin,
        SimpleNamespace(
            contest_settings={}, process_macro=lambda macro, cut=True: macro
        ),
    )
    prefill = contact_info._contest_prefill(
        contest, "DL1ABC", 3.5, "CW", {"NR": ""}, None
    )
    assert "NR" not in prefill


def test_cwt_prefills_call_history_name_and_number():
    """CWT's history row has separate Name and Exch1 columns."""

    class Database:
        def fetch_previous_qso(self, call):
            return {}

        def fetch_call_history(self, call):
            return {"Call": call, "Name": "MIKE", "Exch1": "123"}

    parent = SimpleNamespace(
        pref={"use_call_history": True},
        database=Database(),
        radio_state={"vfoa": 7010000, "mode": "CW"},
    )
    contest = load_contest("cwt", parent)
    prefill, _mismatch, line, name, location = contact_info.recall_prefill_details(
        parent, contest, "K1ABC", band=7.0, mode="CW"
    )
    assert prefill == {"Name": "MIKE", "Exchange1": "123"}
    assert line == "K1ABC, MIKE, 123"
    assert (name, location) == ("MIKE", "")


def test_cwt_needs_no_history_mapping_or_contact_override():
    contest = load_contest("cwt", SimpleNamespace())
    assert contest.HistoryPrefill == {}
    assert type(contest).set_contact_vars is ContestBase.set_contact_vars


def test_build_reports_wags_invalid_status(headless, monkeypatch):
    """A non-DL entrant may only work DL stations."""
    harness = loaded("wag/K6GTE", headless, monkeypatch)
    outside = harness.contest.contact_info("K1ABC", band=3.5, mode="CW")
    assert (outside.is_invalid, outside.reason) == (True, "DL stations only!")

    inside = harness.contest.contact_info("DL1ABC", band=3.5, mode="CW")
    assert (inside.is_invalid, inside.reason) == (False, "")


def test_mults_are_computed_after_the_prefill(headless, monkeypatch):
    """A multiplier sees the value the hook merged, not the bare recall."""
    harness = loaded("randomgram/K6GTE", headless, monkeypatch)
    contest = harness.contest
    seen = {}

    monkeypatch.setattr(
        contest, "prefill_contact", lambda *args, **kwargs: {"NR": "ABC"}
    )

    def contact_mults(fields, is_invalid=False):
        seen["nr"] = fields.get("NR")
        seen["is_invalid"] = is_invalid
        return ()

    monkeypatch.setattr(contest, "contact_mults", contact_mults)
    contest.contact_info("K5ABC", band=14.0, mode="CW")
    assert seen["nr"] == "ABC"
    assert seen["is_invalid"] is False


@pytest.mark.parametrize(
    "case_id", ["john_moyle_field_day/K6GTE", "trans_tasman/VK2ABC"]
)
def test_a_multi_op_serial_restarts_on_each_band(case_id, headless, monkeypatch):
    """Both band-serial contests ask the log for this band's last number."""
    harness = loaded(case_id, headless, monkeypatch)
    harness.contest_settings["OperatorCategory"] = "MULTI-OP"
    contest_nr = harness.pref["contest"]
    harness.database.exec_sql_commit(
        "delete from dxlog where ContestNR = ?;", (contest_nr,)
    )
    for ts, call, band, sent in (
        ("2026-01-03 12:00:00", "A1AA", 3.5, 1),
        ("2026-01-03 12:01:00", "A2AA", 3.5, 2),
        ("2026-01-03 12:02:00", "A3AA", 7.0, 1),
    ):
        harness.database.exec_sql_insert(
            "dxlog",
            {
                "TS": ts,
                "Call": call,
                "Run1Run2": 0,
                "ContestNR": contest_nr,
                "Band": band,
                "Mode": "CW",
                "SentNr": sent,
            },
        )

    harness.contact = {"Band": 3.5}
    assert harness.contest.prefill_contact(
        "K1ABC", 3.5, "CW", {}, entry=harness.entry
    ) == {"SentNr": "003"}
    harness.contact = {"Band": 7.0}
    assert harness.contest.prefill_contact(
        "K1ABC", 7.0, "CW", {}, entry=harness.entry
    ) == {"SentNr": "002"}
    harness.contact = {"Band": 14.0}
    assert harness.contest.prefill_contact(
        "K1ABC", 14.0, "CW", {}, entry=harness.entry
    ) == {"SentNr": "001"}


def test_build_fills_country_facts_on_a_supplied_contact(headless, monkeypatch):
    """A supplied contact gets missing country facts without being modified."""
    harness = loaded("wag/K6GTE", headless, monkeypatch)
    called = []
    monkeypatch.setattr(
        harness.contest,
        "prefill_contact",
        lambda *args: called.append(True) or {"NR": "OVERWRITE"},
    )
    contact = {"Call": "DL1ABC", "Band": 3.5, "Mode": "CW"}

    info = contact_info.build(harness, harness.contest, "DL1ABC", contact=contact)

    assert called == []
    assert (info.prefix, info.continent) == ("DL", "EU")
    assert info.zone > 0
    assert info.points == 3
    assert contact == {"Call": "DL1ABC", "Band": 3.5, "Mode": "CW"}


def test_fill_country_facts_updates_a_contact_in_place(headless, monkeypatch):
    """The save path fills facts before projecting the entry boxes."""
    harness = loaded("ok1wc/K6GTE", headless, monkeypatch)
    contact = {"Call": "DL1ABC", "CountryPrefix": ""}
    contact_info.fill_country_facts(harness, "DL1ABC", contact)
    assert contact["CountryPrefix"] == "DL"
    assert contact["Continent"] == "EU"
    assert contact["ZN"] > 0
    assert contact["Call"] == "DL1ABC"

    kept = {"Call": "DL1ABC", "CountryPrefix": "XX", "Continent": "NA", "ZN": 5}
    contact_info.fill_country_facts(harness, "DL1ABC", kept)
    assert (kept["CountryPrefix"], kept["Continent"], kept["ZN"]) == ("XX", "NA", 5)


def test_build_keeps_facts_already_on_a_supplied_contact(headless, monkeypatch):
    """A supplied contact's own country facts are authoritative."""
    harness = loaded("ok1wc/K6GTE", headless, monkeypatch)
    contact = {
        "Call": "DL1ABC",
        "Band": 14.0,
        "Mode": "CW",
        "CountryPrefix": "XX",
        "Continent": "NA",
    }
    info = contact_info.build(harness, harness.contest, "DL1ABC", contact=contact)
    assert (info.prefix, info.continent) == ("XX", "NA")


def test_build_marks_own_call_without_a_contest(headless, monkeypatch):
    """The exact station call is myself even without a contest loaded."""
    harness = loaded("ok1wc/K6GTE", headless, monkeypatch)
    call = harness.station["Call"]
    info = contact_info.build(
        harness, None, call, contact={"Call": call, "Band": 7.0, "Mode": "CW"}
    )
    assert info.is_myself is True
    assert info.is_invalid is True
    assert info.reason == "Myself"
    assert info.points == 0


def test_apply_writes_points_flags_and_missing_facts():
    contact = {
        "CountryPrefix": "",
        "Continent": "",
        "ZN": 0,
        "Points": 99,
        "IsMultiplier1": 1,
        "IsMultiplier2": 1,
        "IsMultiplier3": 1,
    }
    info = ContactInfo(
        call="DL1ABC",
        prefix="DL",
        continent="EU",
        zone=14,
        points=3,
        mults=(
            MultInfo(name="A", type="a", value="DL", is_new=True),
            MultInfo(name="B", type="b", value="14", is_new=False),
        ),
    )
    contact_info.apply(contact, info)
    assert contact["Points"] == 3
    assert (contact["CountryPrefix"], contact["Continent"], contact["ZN"]) == (
        "DL",
        "EU",
        14,
    )
    assert contact["IsMultiplier1"] == 1
    assert contact["IsMultiplier2"] == 0
    assert contact["IsMultiplier3"] == 0


def test_apply_zeros_invalid_and_dupe_contacts():
    for kwargs in (
        {"is_invalid": True},
        {"is_dupe": True},
        {"is_myself": True},
    ):
        contact = {
            "CountryPrefix": "K",
            "Continent": "NA",
            "ZN": 5,
            "Points": 9,
            "IsMultiplier1": 1,
            "IsMultiplier2": 1,
            "IsMultiplier3": 1,
        }
        info = ContactInfo(call="DL1ABC", points=3, **kwargs)
        contact_info.apply(contact, info)
        assert contact["Points"] == 0
        assert [contact[f"IsMultiplier{n}"] for n in (1, 2, 3)] == [0, 0, 0]
        assert (contact["CountryPrefix"], contact["Continent"], contact["ZN"]) == (
            "K",
            "NA",
            5,
        )


def test_contact_info_does_not_import_qt():
    """The data layer stays importable without a QApplication."""
    source = Path(contact_info.__file__).read_text(encoding="utf-8")
    roots = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".")[0])
    assert "PyQt6" not in roots


@pytest.mark.parametrize(
    "case_id,call,country,band,mode,slot,partials,complete,expected",
    [
        (
            "ukeidx/K6GTE",
            "G4TST",
            "G",
            21.0,
            "CW",
            1,
            ("1", "12", "001", "001 "),
            "001 PA",
            "PA",
        ),
        (
            "helvetia/K6GTE",
            "HB9TST",
            "HB",
            14.0,
            "CW",
            0,
            ("1", "12", "Z", "ZZ"),
            "AG",
            "AG",
        ),
        (
            "ari_dx/K6GTE",
            "I2TST",
            "I",
            14.0,
            "CW",
            0,
            ("1", "12", "M"),
            "TO",
            "TO",
        ),
        (
            "canada_day/K6GTE",
            "VE3TST",
            "VE",
            14.0,
            "CW",
            0,
            ("1", "12", "O", "ZZ"),
            "BC",
            "BC",
        ),
        (
            "darc_xmas/DL1ABC",
            "DL1TST",
            "DL",
            14.0,
            "CW",
            1,
            ("1", "12", "A", "NM"),
            "A01",
            "A01",
        ),
    ],
)
def test_a_partial_exchange_is_not_a_new_multiplier(
    headless,
    monkeypatch,
    case_id,
    call,
    country,
    band,
    mode,
    slot,
    partials,
    complete,
    expected,
):
    harness = loaded(case_id, headless, monkeypatch)
    contest = harness.contest
    for nr in partials:
        info = contact_info.build(
            harness,
            contest,
            call,
            contact={
                "Call": call,
                "CountryPrefix": country,
                "NR": nr,
                "Band": band,
                "Mode": mode,
            },
        )
        assert info.mults[slot].value is None
        assert info.mults[slot].is_new is False

    info = contact_info.build(
        harness,
        contest,
        call,
        contact={
            "Call": call,
            "CountryPrefix": country,
            "NR": complete,
            "Band": band,
            "Mode": mode,
        },
    )
    assert info.mults[slot].value == expected
    assert info.mults[slot].is_new is True
