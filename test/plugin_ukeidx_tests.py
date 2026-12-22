"""Tests for the UKEI-DX plugin."""

import sqlite3
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from not1mm.lib.contest import load_contest


@pytest.mark.parametrize(
    "contest,empty_exchange",
    [("ukeidx", "000 --"), ("rsgb_iota", "0000 ------")],
)
def test_cabrillo_empty_exchange_logs_zero(contest, empty_exchange, tmp_path):
    ctx = MagicMock()
    ctx.station = {"Call": "DL1ABC"}
    ctx.contest_settings = {}
    ctx.database.get_ops.return_value = []
    ctx.database.fetch_all_contacts_asc.return_value = [
        {
            "TS": "2026-01-24 12:00:00",
            "Mode": "CW",
            "Freq": 14025.0,
            "StationPrefix": "DL1ABC",
            "SNT": "599",
            "SentNr": "",
            "Call": "G4ABC",
            "RCV": "599",
            "NR": "",
        }
    ]
    load_contest(contest, ctx).cabrillo(str(tmp_path / "test.log"), "ascii")
    assert "Cabrillo saved" in ctx.show_message_box.call_args[0][0]
    [logfile] = tmp_path.glob("*.log")
    qso = [x for x in logfile.read_text().splitlines() if x.startswith("QSO:")]
    assert len(qso) == 1
    assert f"599 {empty_exchange} G4ABC" in qso[0]
    assert qso[0].endswith(f"599 {empty_exchange}")


@pytest.mark.parametrize(
    "nr,expected",
    [
        ("001 G", "G"),
        ("002 DL", "DL"),
        ("003DL", "DL"),
        ("1", None),
        ("12", None),
        ("001", None),
        ("001 ", None),
        ("001G", None),
    ],
)
def test_the_district_key_waits_for_a_complete_exchange(nr, expected):
    contest = load_contest("ukeidx", SimpleNamespace())
    assert contest.mult_value(2, {"NR": nr}) == expected


def test_the_sql_district_key_agrees_with_python():
    contest = load_contest("ukeidx", SimpleNamespace())
    expression = contest.mult_sql(2)
    database = sqlite3.connect(":memory:")
    database.execute("create table log (NR INTEGER)")
    for nr in ("001", "12", "001 G", "002 DL", "003DL", "G", "001G"):
        database.execute("delete from log")
        database.execute("insert into log values (?)", (nr,))
        sql_value = database.execute(f"select ({expression}) from log").fetchone()[0]
        assert sql_value == contest.mult_value(2, {"NR": nr})
