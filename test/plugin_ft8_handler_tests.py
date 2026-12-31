"""Tests for the UDP ADIF (ft8_handler) entry point of the CW sprint plugins."""

from types import SimpleNamespace

import pytest

from contest_harness import EntryFacade
from not1mm.lib.contact_info import ContactInfo
from not1mm.lib.contest import load_contest

BASE_PACKET = {
    "CALL": "DL2DSL",
    "MODE": "CW",
    "FREQ": "7.029500",
    "BAND": "40M",
    "RST_SENT": "599",
    "RST_RCVD": "599",
    "QSO_DATE": "20240904",
    "TIME_ON": "212800",
}


class FakeLineEdit:
    """Stands in for a QLineEdit."""

    def __init__(self, text=""):
        self._text = text

    def text(self):
        """Return the field contents."""
        return self._text

    def setText(self, text):  # pylint: disable=invalid-name
        """Set the field contents."""
        self._text = text


class FakeDatabase:
    """Just enough database for the plugins' set_contact_vars()."""

    def __init__(self):
        self.current_contest = 1

    @staticmethod
    def fetch_call_exists(_call):
        """Callsign has not been worked yet."""
        return {"call_count": 0}

    @staticmethod
    def fetch_sect_band_exists(_sect, _band):
        """Section has not been worked on this band yet."""
        return {"sect_count": 0}

    @staticmethod
    def mult_key_exists(*_args, **_kwargs):
        """No multiplier of this key is in the log yet."""
        return {"count": 0}


class FakeMainWindow:
    """Stands in for the not1mm main window the plugins are handed."""

    def __init__(self, contest_name):
        self.contest = None
        self.callsign = FakeLineEdit()
        self.sent = FakeLineEdit("599")
        self.receive = FakeLineEdit("599")
        self.other_1 = FakeLineEdit()
        self.other_2 = FakeLineEdit()
        self.fields = SimpleNamespace(
            SNTText=self.sent,
            RCVText=self.receive,
            SntNrText=self.other_1,
            Exchange1Text=self.other_2,
            NameText=self.other_1,
            RcvNrText=self.other_2,
            SectText=self.other_2,
        )
        self.contact = {}
        self.contest_settings = {"SentExchange": "JOE 5678"}
        self.is_dupe = 0
        self.database = FakeDatabase()
        self.saved = None
        self.entry = EntryFacade(self)
        self.contest = load_contest(contest_name, self)
        declared = {box.spec.name for box in self.contest.entry_boxes()}
        for name in list(vars(self.fields)):
            if name not in declared:
                delattr(self.fields, name)

    def save_contact(self):
        """Mimic the part of the real save_contact() the plugins rely on."""
        self.contest.set_contact_vars(self.contact, self.entry)
        self.contest.fill_fixed_sent_exchange(self.contact, self.entry)
        info = ContactInfo(
            call=self.contact.get("Call", ""),
            mults=self.contest.contact_mults(self.contact),
        )
        self.contest.mark_multipliers(self.contact, info)
        self.contact["Points"] = self.contest.points(self.contact)
        self.saved = dict(self.contact)


def log_packet(contest_name, **fields):
    """Feed one ADIF packet to the plugin and return the stored contact."""
    window = FakeMainWindow(contest_name)
    window.contest.ft8_handler(window.entry, {**BASE_PACKET, **fields})
    return window.saved


@pytest.mark.parametrize("contest_name", ["cwt", "k1usn_sst", "icwc_mst", "cwo"])
def test_common_fields(contest_name):
    """Every plugin logs the call, mode, frequency and band."""
    contact = log_packet(
        contest_name, NAME="BOB", SRX="1234", SRX_STRING="1234", STX="5678"
    )
    assert contact["Call"] == "DL2DSL"
    assert contact["Mode"] == "CW"
    assert contact["Freq"] == 7029.5
    assert contact["QSXFreq"] == 7029.5
    assert contact["Band"] == "7.0"
    assert contact["Points"] == 1


def test_cwt_name_and_number():
    """CWT stores the name in Name and the member number/state in Exchange1."""
    contact = log_packet("cwt", NAME="BOB", SRX_STRING="1234")
    assert contact["Name"] == "BOB"
    assert contact["Exchange1"] == "1234"
    assert contact["SentNr"] == "JOE 5678"
    assert contact["IsMultiplier1"] == 1
    assert contact["SNT"] == "599"
    assert contact["RCV"] == "599"


def test_cwt_log_columns_include_name():
    contest = load_contest("cwt", SimpleNamespace())
    assert "Name" in contest.LogInfo


def test_cwt_falls_back_to_srx():
    """CWT accepts the member number in SRX when SRX_STRING is absent."""
    contact = log_packet("cwt", NAME="BOB", SRX="1234")
    assert contact["Exchange1"] == "1234"


def test_cwt_cwa():
    """CWT accepts a non member 'CWA' or state in place of the number."""
    contact = log_packet("cwt", NAME="BOB", SRX_STRING="CWA")
    assert contact["Exchange1"] == "CWA"


def test_sst_name_and_spc():
    """SST stores the name in Name and the state/province/country in Sect."""
    contact = log_packet("k1usn_sst", NAME="BOB", STATE="CA")
    assert contact["Name"] == "BOB"
    assert contact["Sect"] == "CA"
    assert contact["IsMultiplier1"] == 1


def test_sst_srx_string_and_dx_default():
    """SST falls back to SRX_STRING, then to DX."""
    assert log_packet("k1usn_sst", NAME="BOB", SRX_STRING="ON")["Sect"] == "ON"
    assert log_packet("k1usn_sst", NAME="BOB")["Sect"] == "DX"


def test_sst_dx_is_not_a_multiplier():
    """A non W/VE station's "DX" is not a section multiplier."""
    contact = log_packet("k1usn_sst", NAME="BOB")
    assert contact["Sect"] == "DX"
    assert contact["IsMultiplier1"] == 0


def test_mst_name_number_and_sent_serial():
    """MST splits their name and number, and keeps our sent serial."""
    contact = log_packet("icwc_mst", NAME="BOB", SRX_STRING="1234", STX="5678")
    assert contact["Name"] == "BOB"
    assert contact["NR"] == "1234"
    assert contact["SentNr"] == "5678"
    assert contact["SNT"] == "599"
    assert contact["RCV"] == "599"


def test_mst_name_only():
    """MST copes with a name and no member number."""
    contact = log_packet("icwc_mst", NAME="BOB", STX="5678")
    assert contact["Name"] == "BOB"


def test_cwo_serial_and_name():
    """CW Open stores their serial in NR and their name in Name."""
    contact = log_packet("cwo", NAME="BOB", SRX="1234", STX="5678")
    assert contact["NR"] == "1234"
    assert contact["Name"] == "BOB"
    assert contact["SentNr"] == "5678"
    assert contact["IsMultiplier1"] == 1


def test_mst_srx_string_holding_whole_exchange():
    """MST copes with a logger that puts the whole exchange in SRX_STRING."""
    contact = log_packet("icwc_mst", NAME="BOB", SRX_STRING="BOB 1234", STX="5678")
    assert contact["Name"] == "BOB"
    assert contact["NR"] == "1234"


def test_cwo_partial_exchange_is_still_logged():
    """CW Open still logs the serial when no name was copied."""
    contact = log_packet("cwo", SRX="1234", STX="5678")
    assert contact["NR"] == "1234"
    assert contact["Name"] == ""


def test_cwo_falls_back_to_srx_string():
    """CW Open reads the serial from SRX_STRING like the other sprint plugins."""
    contact = log_packet("cwo", NAME="BOB", SRX_STRING="1234", STX="5678")
    assert contact["NR"] == "1234"
    assert contact["Name"] == "BOB"


def test_cwo_srx_string_holding_whole_exchange():
    """CW Open copes with a logger that puts the whole exchange in SRX_STRING."""
    contact = log_packet("cwo", SRX_STRING="1234 BOB", STX="5678")
    assert contact["NR"] == "1234"
    assert contact["Name"] == "BOB"


def test_cwo_does_not_leak_previous_exchange():
    """A partial packet must not reuse the exchange left over from the last QSO."""
    window = FakeMainWindow("cwo")
    window.contest.ft8_handler(
        window.entry, {**BASE_PACKET, "NAME": "BOB", "SRX": "1234", "STX": "5678"}
    )
    assert window.saved["Name"] == "BOB"
    assert window.saved["NR"] == "1234"

    window.contest.ft8_handler(
        window.entry, {**BASE_PACKET, "CALL": "K6GTE", "NAME": "MIKE", "STX": "5679"}
    )
    assert window.other_2.text() == ""
    assert window.saved["Call"] == "K6GTE"
    assert window.saved["Name"] == "MIKE"
    assert window.saved["NR"] == ""


def test_mst_number_only():
    """MST must not store a received serial as the name when no name was copied."""
    contact = log_packet("icwc_mst", SRX="1234", STX="5678")
    assert contact["Name"] == ""
    assert contact["NR"] == "1234"


def test_mst_srx_string_number_first():
    """MST accepts the whole exchange in SRX_STRING in either order."""
    contact = log_packet("icwc_mst", SRX_STRING="1234 BOB", STX="5678")
    assert contact["Name"] == "BOB"
    assert contact["NR"] == "1234"


def test_every_ft8_handler_takes_entry_and_avoids_parent_proxies():
    import ast

    from contest_harness import ENTRY_PROXY_NAMES
    from not1mm.lib.contest import PLUGIN_PATH

    for path in sorted(PLUGIN_PATH.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.FunctionDef) and node.name == "ft8_handler"):
                continue
            args = [arg.arg for arg in node.args.args]
            assert args[0:2] == ["self", "entry"], path.name
            assert len(args) == 3, path.name
            for attr in ast.walk(node):
                if not (
                    isinstance(attr, ast.Attribute) and attr.attr in ENTRY_PROXY_NAMES
                ):
                    continue
                receiver = attr.value
                is_parent = isinstance(receiver, ast.Name) and receiver.id == "parent"
                is_self_parent = (
                    isinstance(receiver, ast.Attribute)
                    and receiver.attr == "parent"
                    and isinstance(receiver.value, ast.Name)
                    and receiver.value.id == "self"
                )
                assert not (is_parent or is_self_parent), (path.name, attr.attr)


def test_ft8_handler_writes_to_the_passed_entry():
    contest = load_contest("cwt", SimpleNamespace())
    entry = SimpleNamespace(
        callsign=FakeLineEdit(),
        fields=SimpleNamespace(
            NameText=FakeLineEdit(),
            Exchange1Text=FakeLineEdit(),
            SntNrText=FakeLineEdit(),
        ),
        contact={},
        saved=[],
    )
    entry.save_contact = lambda: entry.saved.append(dict(entry.contact))

    contest.ft8_handler(
        entry,
        {**BASE_PACKET, "NAME": "BOB", "SRX_STRING": "1234", "STX": "5678"},
    )

    assert entry.callsign.text() == "DL2DSL"
    assert entry.saved[0]["Name"] == "BOB"
    assert entry.saved[0]["Exchange1"] == "1234"


def test_mainwindow_ft8_wrapper_passes_the_current_entry():
    from not1mm.__main__ import MainWindow

    entry = object()
    packet = {"CALL": "W1AW"}
    calls = []
    contest = SimpleNamespace(
        SupportsFT8=True,
        ft8_handler=lambda passed_entry, passed_packet: calls.append(
            (passed_entry, passed_packet)
        ),
    )
    host = SimpleNamespace(log_entry=entry, contest=contest)

    MainWindow.ft8_handler(host, packet)

    assert calls == [(entry, packet)]
