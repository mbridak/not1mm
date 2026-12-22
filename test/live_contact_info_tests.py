"""Live ContactInfo from the currently filled entry boxes."""

from types import MethodType, SimpleNamespace

from not1mm.__main__ import MainWindow
from not1mm.lib.contest import load_contest


class Edit:
    def __init__(self, text=""):
        self._text = text

    def text(self):
        return self._text

    def setText(self, text):  # noqa: N802
        self._text = text


class Database:
    empty_contact = {
        "Call": "",
        "Band": 0.0,
        "Mode": "",
        "Freq": 0.0,
        "QSXFreq": 0.0,
        "TS": "",
        "CountryPrefix": "",
        "Continent": "",
        "ZN": 0,
        "IsMultiplier1": 0,
        "IsMultiplier2": 0,
        "IsMultiplier3": 0,
        "Points": 0,
    }

    @staticmethod
    def check_dupe(*_args, **_kwargs):
        return {"isdupe": False}

    @staticmethod
    def check_dupe_on_band(*_args, **_kwargs):
        return {"isdupe": False}

    @staticmethod
    def check_dupe_on_band_mode(*_args, **_kwargs):
        return {"isdupe": False}

    @staticmethod
    def mult_key_exists(*_args, **_kwargs):
        return {"count": 0}


def _main(exchange):
    def cty_lookup(call):
        if call == "JA1ABC":
            return {
                call: {
                    "primary_pfx": "JA",
                    "continent": "AS",
                    "cq": 25,
                    "itu": 45,
                    "entity": "Japan",
                }
            }
        return None

    main = SimpleNamespace(
        fields=SimpleNamespace(
            SNTText=Edit("599"),
            RCVText=Edit("599"),
            Exchange1Text=Edit(exchange),
        ),
        database=Database(),
        station={"Call": "K6GTE"},
        station_info={
            "Call": "K6GTE",
            "CountryPrefix": "K",
            "Continent": "NA",
            "CQZone": 3,
            "ITUZone": 6,
        },
        pref={"contest": "1"},
        contest_settings={},
        radio_state={"vfoa": 14020000, "mode": "CW"},
        cty_lookup=cty_lookup,
        RoverLocation="",
        contact={},
    )
    main.contest = load_contest("cq_ww_cw", main)
    main._entry_contact_snapshot = MethodType(
        MainWindow._entry_contact_snapshot, main
    )
    main._live_contact_info = MethodType(MainWindow._live_contact_info, main)
    return main


def test_live_info_uses_the_typed_exchange_box():
    main = _main("14")
    info = main._live_contact_info("JA1ABC")
    assert [mult.value for mult in info.mults] == ["JA", "14"]

    main.fields.Exchange1Text.setText("15")
    info = main._live_contact_info("JA1ABC")
    assert [mult.value for mult in info.mults] == ["JA", "15"]


def test_live_snapshot_fills_facts_without_mutating_the_entry():
    main = _main("14")
    snapshot = main._entry_contact_snapshot("JA1ABC")
    assert snapshot["CountryPrefix"] == "JA"
    assert snapshot["Continent"] == "AS"
    assert snapshot["ZN"] == "14"
    assert main.fields.Exchange1Text.text() == "14"


class Fields:
    def __init__(self, entries):
        self.entries = entries
        self.applied = []

    def field_for_edit(self, obj):
        return obj if obj in self.entries else None

    def apply_prefill(self, prefill, mismatched):
        self.applied.append((prefill, mismatched))


def _focus_main(entries):
    callsign = object()
    fields = Fields(entries)
    main = SimpleNamespace(
        callsign=callsign,
        fields=fields,
        _entry_prefill=({"SentNr": "001"}, frozenset({"SentNr"})),
    )
    main.refreshed = []
    main._refresh_live_contact_status = lambda: main.refreshed.append(True)
    main._reapply_prefill = MethodType(MainWindow._reapply_prefill, main)
    main.entry_focus_out = MethodType(MainWindow.entry_focus_out, main)
    return main


def test_leaving_an_exchange_field_reapplies_prefill():
    exchange = object()
    main = _focus_main({exchange})
    main.entry_focus_out(exchange)
    assert main.fields.applied == [
        ({"SentNr": "001"}, frozenset({"SentNr"}))
    ]
    assert main.refreshed == [True]


def test_leaving_the_callsign_reapplies_before_commit():
    main = _focus_main(set())
    order = []
    main.callsign_commit = lambda: order.append(("commit", len(main.fields.applied)))
    main.entry_focus_out(main.callsign)
    assert main.fields.applied
    assert order == [("commit", 1)]


def test_leaving_an_unrelated_widget_does_not_reapply():
    main = _focus_main(set())
    main.entry_focus_out(object())
    assert main.fields.applied == []
    assert main.refreshed == []


def test_empty_callsign_forgets_cached_prefill():
    main = SimpleNamespace(
        callsign=Edit(""),
        _entry_prefill=({"SentNr": "001"}, frozenset({"SentNr"})),
    )
    statuses = []
    main._show_contact_status = statuses.append
    main._refresh_live_contact_status = MethodType(
        MainWindow._refresh_live_contact_status, main
    )
    main._refresh_live_contact_status()
    assert main._entry_prefill == ({}, frozenset())
    assert statuses == [None]
