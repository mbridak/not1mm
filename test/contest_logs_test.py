"""Run every contest plugin against its test log and compare the export 1:1.

Fixtures live in ``not1mm/contest/<plugin>[/<case>]/``: ``contest.adif`` is the
input, ``contest.json`` the fixture (station, contest settings, prefs) and
``contest.log`` (or ``contest.edi`` for VHF contests) the expected export.

These tests pin the ADIF-import and export-formatting behaviour of each plugin.
Contest *scoring* is asserted separately, because ``imp_adif`` does not run the
plugin's ``points()`` for every contest.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from PyQt6 import QtWidgets

import not1mm
from not1mm.lib import plugin_common

from contest_harness import (
    CONTEST_DIR,
    Case,
    ContestHarness,
    DummyProgress,
    discover_cases,
    export_record_count,
    validate_adif_lengths,
)

CASES = discover_cases()


@pytest.fixture
def headless(monkeypatch, tmp_path):
    """Neutralise plugin_common's Qt bits and redirect ``Path.home()``."""
    monkeypatch.setattr(plugin_common, "QProgressDialog", DummyProgress)
    monkeypatch.setattr(
        plugin_common.QCoreApplication, "processEvents", staticmethod(lambda: None)
    )
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    monkeypatch.setattr(
        plugin_common, "get_export_filename", lambda _, name, __: str(tmp_path / name)
    )
    # fd_srr picks an output *directory* for its per-band EDI files.
    monkeypatch.setattr(
        QtWidgets.QFileDialog,
        "getExistingDirectory",
        staticmethod(lambda *args, **kwargs: str(tmp_path)),
    )
    return tmp_path


def test_every_plugin_has_a_fixture_directory():
    """Each contest plugin gets a ``not1mm/contest/<plugin>/`` home."""
    plugins = {
        path.stem
        for path in (Path(not1mm.__file__).parent / "plugins").glob("*.py")
        if path.stem != "__init__"
    }
    directories = {path.name for path in CONTEST_DIR.iterdir() if path.is_dir()}
    missing = sorted(plugins - directories)
    assert not missing, f"missing not1mm/contest/ directories: {missing}"


@pytest.mark.parametrize("case", CASES, ids=[case.id for case in CASES])
def test_contest_log(case, headless, monkeypatch):

    validate_adif_lengths(case.adif)

    if not case.exports:
        pytest.skip(f"{case.id}: the plugin writes no Cabrillo/EDI log")

    harness = ContestHarness(case.contest, case, headless, monkeypatch)
    expected = case.golden("edi" if harness.contest.WritesEDI else "log")
    assert expected.exists(), f"{case.id}: missing golden {expected.name}"

    plugin_common.import_adif(harness)

    produced = harness.export(headless)
    assert produced is not None, f"{case.id}: plugin produced no export"
    assert (
        produced.read_bytes() == expected.read_bytes()
    ), f"{case.id}: export differs from {expected.name}"


def test_adif_import_fills_the_country_facts(headless, monkeypatch, tmp_path):
    """ADIF makes CONTINENT and COUNTRYPREFIX optional; the importer fills them.

    A live contact gets them when the callsign is checked.  An imported log has
    not been through that, so the importer supplies what the file did not.
    """
    import re

    case = next(case for case in CASES if case.id == "ok1wc/K6GTE")
    text = case.adif.read_text(encoding="ascii", errors="replace")
    for field in ("COUNTRYPREFIX", "CONTINENT", "APP_N1MM_CONTINENT", "WPXPREFIX"):
        text = re.sub(rf"<{field}:\d+>[^<]*", "", text)

    fixture_dir = tmp_path / "stripped"
    fixture_dir.mkdir()
    (fixture_dir / f"{case.name}.adif").write_text(text, encoding="ascii")
    (fixture_dir / f"{case.name}.json").write_text(
        case.config.read_text(encoding="utf-8"), encoding="utf-8"
    )
    stripped = Case(case.contest, case.name, fixture_dir)

    home = tmp_path / "fill-home"
    home.mkdir()
    harness = ContestHarness(stripped.contest, stripped, home, monkeypatch)
    plugin_common.import_adif(harness)

    rows = harness.database.fetch_all_contacts_asc()
    assert rows
    assert all(row.get("Continent") for row in rows)
    assert all(row.get("CountryPrefix") for row in rows)
    assert all(row.get("WPXPrefix") for row in rows)


def test_adif_import_refreshes_spots(headless, monkeypatch):
    case = CASES[0]
    harness = ContestHarness(case.contest, case, headless, monkeypatch)
    called = []
    harness.spots = SimpleNamespace(refresh=lambda: called.append(True))

    plugin_common.import_adif(harness)

    assert called == [True]


@pytest.mark.parametrize("case", CASES, ids=[case.id for case in CASES])
def test_contest_score(case, headless, monkeypatch):
    """The scored log must match the hand-checked numbers in contest.json."""
    expected = json.loads(case.config.read_text(encoding="utf-8"))["expected"]

    harness = ContestHarness(case.contest, case, headless, monkeypatch)
    plugin_common.import_adif(harness)
    harness.score_log()

    assert harness.contest.show_qso() == expected["qsos"], f"{case.id}: qso count"
    if expected["mults"] is not None:
        assert harness.contest.show_mults() == expected["mults"], f"{case.id}: mults"
    assert harness.contest.calc_score() == expected["score"], f"{case.id}: score"


@pytest.mark.parametrize("case", CASES, ids=[case.id for case in CASES])
def test_log_points_match_the_scoring(case, headless, monkeypatch):
    """The points recorded in the log must be what the plugin scores.

    N1MM and not1mm write the Points column into a log as APP_N1MM_POINTS, so
    every fixture contact carries what it is worth.  Scoring the imported log
    has to reproduce that contact by contact - the total in ``expected`` can
    hide two contacts trading points.
    """

    text = case.adif.read_text(encoding="ascii", errors="replace")
    assert (
        text.count("APP_N1MM_POINTS") == text.count("<EOR>") > 0
    ), f"{case.id}: every contact must carry APP_N1MM_POINTS"

    harness = ContestHarness(case.contest, case, headless, monkeypatch)
    plugin_common.import_adif(harness)
    recorded = {
        (contact.get("Call", ""), str(contact.get("TS", ""))): int(
            contact.get("Points") or 0
        )
        for contact in harness.database.fetch_all_contacts_asc()
    }

    harness.score_log()
    scored = {
        (contact.get("Call", ""), str(contact.get("TS", ""))): int(
            contact.get("Points") or 0
        )
        for contact in harness.database.fetch_all_contacts_asc()
    }
    assert scored == recorded, f"{case.id}: the plugin scores differently from the log"


@pytest.mark.parametrize("case", CASES, ids=[case.id for case in CASES])
def test_dupes_are_exported(case, headless, monkeypatch):
    """Every logged contact reaches the output, duplicate contacts included."""
    expected = json.loads(case.config.read_text(encoding="utf-8"))["expected"]

    harness = ContestHarness(case.contest, case, headless, monkeypatch)

    # dupe_type 4 contests never de-dupe, and the dupe_type 5 checks compare
    # against the wall clock (a 2/3 hour window), which a historical timestamp
    # cannot exercise deterministically. Everywhere else a dupe must be logged.
    if harness.contest.dupe_type in (1, 2, 3):
        assert expected.get("dupes", 0) >= 1, f"{case.id}: the log must exercise a dupe"

    if not case.exports:
        pytest.skip(f"{case.id}: the plugin writes no Cabrillo/EDI log")

    plugin_common.import_adif(harness)
    logged = len(harness.database.fetch_all_contacts_asc())

    golden = case.golden("edi" if harness.contest.WritesEDI else "log")
    written = export_record_count(golden)
    assert written == logged, (
        f"{case.id}: {golden.name} holds {written} QSO records but the log has "
        f"{logged} contacts; duplicate contacts must not be dropped"
    )
