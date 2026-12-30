from types import SimpleNamespace

import pytest

from not1mm.lib.contest import load_contest
from not1mm.lib.contact_info import ContactInfo
from not1mm.plugins import rsgb_commonwealth_beru as beru
from contest_harness import EntryFacade, points_of


class FakeField:
    """Minimal stand-in for a QLineEdit."""

    def __init__(self, text=""):
        self._text = text

    def text(self):
        return self._text


class FakeDatabase:
    """Minimal stand-in for DataBase."""

    def __init__(self, bonus_count=0):
        self.bonus_count = bonus_count
        self.queries = []
        self.saved = []

    def exec_sql(self, query):
        self.queries.append(query)
        return {"bonus_count": self.bonus_count}

    def fetch_all_contacts_asc(self):
        return self.contacts

    def change_contact(self, contact):
        self.saved.append(dict(contact))


CTY = {
    "K": {
        "entity": "United States of America",
        "continent": "NA",
        "primary_pfx": "K",
    },
    "VE": {"entity": "Canada", "continent": "NA", "primary_pfx": "VE"},
    "VK": {"entity": "Australia", "continent": "OC", "primary_pfx": "VK"},
    "ZS": {"entity": "South Africa", "continent": "AF", "primary_pfx": "ZS"},
    "G": {"entity": "England", "continent": "EU", "primary_pfx": "G"},
    "GM": {"entity": "Scotland", "continent": "EU", "primary_pfx": "GM"},
    "F": {"entity": "France", "continent": "EU", "primary_pfx": "F"},
    "JA": {"entity": "Japan", "continent": "AS", "primary_pfx": "JA"},
    "ZL": {"entity": "New Zealand", "continent": "OC", "primary_pfx": "ZL"},
    "VU": {"entity": "India", "continent": "AS", "primary_pfx": "VU"},
}


def _mark(contest, contact):
    info = ContactInfo(
        call=contact.get("Call", ""),
        mults=contest.contact_mults(contact),
    )
    contest.mark_multipliers(contact, info)


def make_parent(
    my_call,
    their_call,
    rcv_nr="001",
    dupe=False,
    bonus_count=0,
    band=14.0,
    ts="2025-03-08 12:00:00",
):
    """Build a fake MainWindow sufficient for the contest under test."""

    class FakeWindow:
        pass

    fake = FakeWindow()
    fake.station = {"Call": my_call}
    fake.contact = {
        "Call": their_call,
        "Band": band,
        "TS": ts,
        "NR": "",
        "SNT": "",
        "RCV": "",
        "SentNr": "",
        "IsMultiplier1": 0,
        "IsMultiplier2": 0,
    }
    fake.is_dupe = 1 if dupe else 0
    fake.pref = {"contest": "1"}
    fake.callsign = FakeField(their_call)

    class Fields(SimpleNamespace):
        def __iter__(self):
            for name, column in (
                ("SNTText", "SNT"),
                ("RCVText", "RCV"),
                ("SntNrText", "SentNr"),
                ("RcvNrText", "NR"),
            ):
                yield SimpleNamespace(
                    spec=SimpleNamespace(column=column),
                    edit=getattr(self, name),
                )

    fake.fields = Fields(
        SNTText=FakeField("599"),
        RCVText=FakeField("599"),
        SntNrText=FakeField("023"),
        RcvNrText=FakeField(rcv_nr),
    )
    fake.database = FakeDatabase(bonus_count)

    def cty_lookup(call):
        base = beru.get_base_call(call)
        prefix = base[:2]
        if prefix not in CTY:
            prefix = base[:1]
        if prefix in CTY:
            return {base: CTY[prefix]}
        return None

    fake.cty_lookup = cty_lookup
    # A logged row carries the facts cty.dat gives; the rules read them.
    result = cty_lookup(their_call)
    item = (result.get(next(iter(result))) if result else None) or {}
    fake.contact["Continent"] = item.get("continent", "")
    fake.contact["CountryPrefix"] = item.get("primary_pfx", "")
    fake.entry = EntryFacade(fake)
    return fake


@pytest.mark.parametrize(
    "call,expected",
    [
        ("G4ABC", "G4ABC"),
        ("G4ABC/P", "G4ABC"),
        ("VP8/G4ABC", "VP8"),
        ("VE3/G4ABC", "VE3"),
        ("G4ABC/MM", "G4ABC"),
        ("G4ABC/7", "G4ABC"),
        ("", ""),
    ],
)
def test_get_base_call(call, expected):
    assert beru.get_base_call(call) == expected


@pytest.mark.parametrize(
    "exchange,expected",
    [
        ("001", False),
        ("001 HQ", True),
        ("HQ", True),
        ("hq", True),
        ("12HQ3", False),
        ("", False),
    ],
)
def test_is_hq_station(exchange, expected):
    assert beru.is_hq_station(exchange) is expected


@pytest.mark.parametrize(
    "call,expected",
    [
        ("VE3ABC", "VE3"),
        ("VO1XYZ", "VO1"),
        ("VY1ZZZ", "VY1"),
        ("VK3DEF", "VK3"),
        ("VK9CABC", "VK9C"),
        ("ZS5HIJ", "ZS5"),
        ("ZL1KL", "ZL1"),
    ],
)
def test_get_commonwealth_area_multi_area_countries(call, expected):
    parent = make_parent("K6GTE", call)
    assert (
        load_contest("rsgb_commonwealth_beru", parent).get_commonwealth_area(
            parent.contact
        )
        == expected
    )


def test_points_same_continent_commonwealth():
    parent = make_parent("K6GTE", "VE3ABC")
    parent.contact["IsMultiplier2"] = 0
    assert points_of(load_contest("rsgb_commonwealth_beru", parent)) == 5


def test_points_different_continent_commonwealth():
    parent = make_parent("K6GTE", "ZL1KL")
    parent.contact["IsMultiplier2"] = 0
    assert points_of(load_contest("rsgb_commonwealth_beru", parent)) == 10


def test_points_non_commonwealth_zero():
    parent = make_parent("K6GTE", "JAIABC")
    assert points_of(load_contest("rsgb_commonwealth_beru", parent)) == 0
    parent = make_parent("G4ABC", "FABCD")
    assert points_of(load_contest("rsgb_commonwealth_beru", parent)) == 0


def test_points_own_call_area_zero():
    parent = make_parent("VE3ABC", "VE3XYZ")
    assert points_of(load_contest("rsgb_commonwealth_beru", parent)) == 0
    parent = make_parent("VK3DEF", "VK3GHI")
    assert points_of(load_contest("rsgb_commonwealth_beru", parent)) == 0


def test_points_different_call_area_same_entity_ok():
    parent = make_parent("VE3ABC", "VE2XYZ")
    assert points_of(load_contest("rsgb_commonwealth_beru", parent)) == 5
    parent = make_parent("VK3DEF", "VK5GHI")
    assert points_of(load_contest("rsgb_commonwealth_beru", parent)) == 5


def test_points_home_nations_zero():
    parent = make_parent("G4ABC", "GM3XYZ")
    assert points_of(load_contest("rsgb_commonwealth_beru", parent)) == 0


def test_points_hq_in_own_call_area():
    parent = make_parent("VE3ABC", "VE3HQ", rcv_nr="001 HQ")
    contest = load_contest("rsgb_commonwealth_beru", parent)
    contest.set_contact_vars(parent.contact, parent.entry)
    _mark(contest, parent.contact)
    # Own area, but HQ stations are always worth points.
    assert parent.contact["IsMultiplier2"] == 1
    assert points_of(contest) == 25


def test_bonus_flag_first_three_per_band():
    parent = make_parent("K6GTE", "VE3ABC", bonus_count=0)
    contest = load_contest("rsgb_commonwealth_beru", parent)
    contest.set_contact_vars(parent.contact, parent.entry)
    _mark(contest, parent.contact)
    assert parent.contact["IsMultiplier2"] == 1
    assert points_of(contest) == 25

    parent = make_parent("K6GTE", "VE3ABC", bonus_count=2)
    contest = load_contest("rsgb_commonwealth_beru", parent)
    contest.set_contact_vars(parent.contact, parent.entry)
    _mark(contest, parent.contact)
    assert parent.contact["IsMultiplier2"] == 1
    assert points_of(contest) == 25

    parent = make_parent("K6GTE", "VE3ABC", bonus_count=3)
    contest = load_contest("rsgb_commonwealth_beru", parent)
    contest.set_contact_vars(parent.contact, parent.entry)
    _mark(contest, parent.contact)
    assert parent.contact["IsMultiplier2"] == 0
    assert points_of(contest) == 5


def test_no_bonus_for_non_commonwealth():
    parent = make_parent("K6GTE", "JAIABC", bonus_count=0)
    contest = load_contest("rsgb_commonwealth_beru", parent)
    contest.set_contact_vars(parent.contact, parent.entry)
    _mark(contest, parent.contact)
    assert parent.contact["IsMultiplier2"] == 0
    assert points_of(contest) == 0


def test_set_contact_vars_stores_exchange():
    parent = make_parent("K6GTE", "VU2XYZ", rcv_nr="047", bonus_count=0)
    contest = load_contest("rsgb_commonwealth_beru", parent)
    contest.set_contact_vars(parent.contact, parent.entry)
    _mark(contest, parent.contact)
    assert parent.contact["SNT"] == "599"
    assert parent.contact["RCV"] == "599"
    assert parent.contact["SentNr"] == "023"
    assert parent.contact["NR"] == "047"
    assert parent.contact["IsMultiplier2"] == 1
    assert parent.database.queries, "bonus count query was not issued"


def test_recalculate_mults_caps_three_bonuses_per_band():
    parent = make_parent("K6GTE", "VE3ABC")

    def make_contact(idx, call, band):
        result = parent.cty_lookup(call)
        item = (result.get(next(iter(result))) if result else None) or {}
        return {
            "Call": call,
            "Band": band,
            "TS": f"2025-03-08 12:00:0{idx}",
            "NR": "001",
            "Continent": item.get("continent", ""),
            "CountryPrefix": item.get("primary_pfx", ""),
            "IsMultiplier1": 1,
            "IsMultiplier2": 1,
            "Points": 999,
        }

    parent.database.contacts = [
        make_contact(1, "VE1AAA", 14.0),
        make_contact(2, "VE2BBB", 14.0),
        make_contact(3, "VE3CCC", 14.0),
        make_contact(4, "VE4DDD", 14.0),  # 4th on 20m: no bonus
        make_contact(5, "VK1EEE", 14.0),  # non-bonus? still Commonwealth, past cap
        make_contact(6, "ZL1FFF", 7.0),  # different band: bonus again
    ]
    load_contest("rsgb_commonwealth_beru", parent).recalculate_mults()
    saved = parent.database.saved
    flags = [contact["IsMultiplier2"] for contact in saved]
    assert flags == [1, 1, 1, 0, 0, 1]
    assert all(contact["IsMultiplier1"] == 0 for contact in saved)
    points_list = [contact["Points"] for contact in saved]
    # NA->NA is 5 pts; NA->OC (VK/ZL) is 10 pts; bonus adds 20.
    assert points_list == [25, 25, 25, 5, 10, 30]


def test_show_mults_and_score():
    parent = make_parent("K6GTE", "VE3ABC")

    class DB(FakeDatabase):
        def fetch_qso_count(self):
            return {"qsos": 42}

        def fetch_points(self):
            return {"Points": 330}

    parent.database = DB()
    contest = load_contest("rsgb_commonwealth_beru", parent)
    assert contest.show_mults() == 0
    assert contest.show_qso() == 42
    assert contest.calc_score() == 330
