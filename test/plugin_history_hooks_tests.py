"""Call history is declarative and no longer bypasses prefill."""

from __future__ import annotations

import ast

from not1mm.lib.contest import PLUGIN_PATH, load_contest
from not1mm.lib.contact_info import history_prefill

HISTORY_METHODS = {"populate_history_info_line", "check_call_history"}


def test_no_plugin_defines_the_old_history_hooks():
    for path in sorted(PLUGIN_PATH.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                assert node.name not in HISTORY_METHODS, (path.name, node.name)


def test_history_line_and_prefill_are_declarative():
    from not1mm.lib import contact_info

    contest = load_contest("naqp_cw", None)
    row = {
        "Call": "W1AW",
        "Name": "Dave",
        "State": "MN",
        "UserText": "note",
    }
    fields = {"Name": "Dave", "State": "MN", "_history": row}
    assert contest.HistoryPrefill == {"Sect": "State"}
    assert contest.history_line(row) == "W1AW, Dave, MN, note"
    assert contact_info._contest_prefill(contest, "W1AW", 14.0, "CW", fields, None) == {
        "Name": "Dave",
        "Sect": "MN",
    }


def test_history_line_skips_zero_valued_fields():
    contest = load_contest("cq_ww_cw", None)
    row = {
        "Call": "K1ABC",
        "Name": "Mike",
        "CQZone": 0,
        "ITUZone": "0",
        "CK": 0,
        "UserText": "note",
    }
    assert contest.history_line(row) == "K1ABC, Mike, note"


def test_history_prefill_uses_previous_qso_before_history():
    mapping = {"NR": "Exch1", "Name": "Name"}
    fields = {
        "_previous": {"NR": "111", "Exchange1": "111", "Name": "Ann"},
        "_history": {"Exch1": "222", "Name": "History"},
    }
    assert history_prefill(fields, mapping) == {"NR": "111", "Name": "Ann"}


def test_history_prefill_returns_complete_managed_map():
    mapping = {"NR": "Exch1", "Name": "Name"}
    assert history_prefill({}, mapping) == {"NR": "", "Name": ""}
