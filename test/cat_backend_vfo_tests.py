"""Real CAT backends' VFO discovery and targeted operations (no hardware)."""

import logging

import pytest
from PyQt6.QtWidgets import QApplication

from not1mm.lib.cat_flrig import FlrigCAT
from not1mm.lib.cat_rigctld import RigctldCAT
from not1mm.lib.cat_tci import TciCAT
from not1mm.lib.tci_client import TCIClient
from not1mm.lib.vfo import VfoDescriptor


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance()
    return instance or QApplication([])


class FakeRigctld(RigctldCAT):
    """Rigctld with scripted replies instead of a socket."""

    def __init__(self, vfos=("VFOA", "VFOB"), active_reply="VFOA"):
        self.interface = "rigctld"
        self.host = "127.0.0.1"
        self.port = 4532
        self.online = True
        self.rigctld_bw = "0"
        self.rigctld_bw_by_vfo = {}
        self.sync_vfos = False
        self.current_vfo = "VFOA"
        self.active_reply = active_reply
        self._vfo_descriptors = []
        self.replies = {
            "f VFOA": "Frequency: 14030000\nRPRT 0\n",
            "f VFOB": "Frequency: 7035000\nRPRT 0\n",
            "m VFOA": "Mode: CW\nPassband: 500\nRPRT 0\n",
            "m VFOB": "Mode: LSB\nPassband: 2400\nRPRT 0\n",
            "l VFOA RFPOWER": "get_level: RFPOWER\n0.5\nRPRT 0\n",
            "M VFOA ?": "set_mode: VFOA:?|CW USB LSB\nRPRT 0\n",
            "\\get_vfo_list": (
                "get_vfo_list: currVFO\nVFOs: " + " ".join(vfos) + "\nRPRT 0\n"
            ),
        }
        self.commands = []
        self.toggleable = vfos

    def rigctld_command(self, command, prefix="+", auto_reinit=True):
        self.commands.append(command)
        if command.startswith("V "):
            target = command.split()[1]
            if target not in self.toggleable:
                return "RPRT -1\n"
            self.current_vfo = target
            self.active_reply = target
            return "RPRT 0\n"
        if command == "v":
            return f"get_vfo: {self.active_reply}\nRPRT 0\n"
        if command.startswith("F "):
            return "RPRT 0\n"
        if command.startswith("M "):
            return "RPRT 0\n"
        return self.replies.get(command, "RPRT 0\n")

    def reinit(self): ...


def test_rigctld_first_get_discovers_before_resolving_the_active_vfo():
    cat = FakeRigctld()
    assert cat.get_vfo() == "14030000"
    assert cat.get_vfo("VFOB") == "7035000"


def test_rigctld_discovers_and_targets_vfos_without_switching():
    cat = FakeRigctld()
    descriptors = cat.discover_vfos()
    assert descriptors == [
        VfoDescriptor("VFOA", "VFOA", can_read_inactive=True, can_write_inactive=True),
        VfoDescriptor("VFOB", "VFOB", can_read_inactive=True, can_write_inactive=True),
    ]
    assert cat.get_active_vfo() == "VFOA"
    assert cat.get_vfo("VFOB") == "7035000"
    assert cat.get_mode("VFOB") == "LSB"
    assert cat.get_bw("VFOB") == "2400"

    cat.commands.clear()
    assert cat.set_vfo("21074000", "VFOB") is True
    assert cat.set_mode("USB", "VFOB") is True
    assert cat.set_bw("1800", "VFOB") is True
    assert "F VFOB 21074000" in cat.commands
    assert "M VFOB USB -1" in cat.commands
    assert "M VFOB LSB 1800" in cat.commands
    assert not any(command.startswith("V ") for command in cat.commands)
    assert cat.get_active_vfo() == "VFOA"


def test_rigctld_active_selection_and_read_only_memory_vfo():
    cat = FakeRigctld(("VFOA", "VFOB", "MEM"))
    descriptors = cat.discover_vfos()
    assert [descriptor.id for descriptor in descriptors] == ["VFOA", "VFOB", "MEM"]
    memory = descriptors[-1]
    assert memory.can_read_inactive is True
    assert memory.can_write_inactive is False
    assert memory.can_select is False

    assert cat.set_active_vfo("MEM") is False
    assert cat.get_active_vfo() == "VFOA"
    assert cat.set_active_vfo("VFOB") is True
    assert cat.get_active_vfo() == "VFOB"
    assert "V VFOB" in cat.commands


def test_rigctld_orders_main_sub_and_preserves_returned_names():
    cat = FakeRigctld(("Sub", "Main", "MEM"), active_reply="Main")
    descriptors = cat.discover_vfos()
    assert [(descriptor.id, descriptor.label) for descriptor in descriptors] == [
        ("Main", "Main"),
        ("Sub", "Sub"),
        ("MEM", "MEM"),
    ]
    assert cat.get_active_vfo() == "Main"


def test_rigctld_does_not_inject_active_or_duplicate_vfo_tokens():
    cat = FakeRigctld(("Sub", "Main", "MEM", "Main"), active_reply="VFOA")
    descriptors = cat.discover_vfos()
    assert [descriptor.id for descriptor in descriptors] == ["Main", "Sub", "MEM"]
    assert [descriptor.label for descriptor in descriptors] == ["Main", "Sub", "MEM"]
    assert cat.get_active_vfo() == "Main"


def test_rigctld_ignores_non_printable_vfo_tokens(caplog):
    cat = FakeRigctld(("Sub", "Main", "\x01", "MEM"), active_reply="Main")
    with caplog.at_level(logging.DEBUG, logger="not1mm.lib.cat_rigctld"):
        descriptors = cat.discover_vfos()
    assert [descriptor.id for descriptor in descriptors] == ["Main", "Sub", "MEM"]
    messages = "\n".join(record.getMessage() for record in caplog.records)
    assert "rigctld ignoring non-printable VFO token='\\x01'" in messages


def test_rigctld_logs_raw_and_duplicate_vfo_discovery_tokens(caplog):
    cat = FakeRigctld(("Sub", "Main", "Main"), active_reply="Main")
    with caplog.at_level(logging.DEBUG, logger="not1mm.lib.cat_rigctld"):
        cat.discover_vfos()
    messages = "\n".join(record.getMessage() for record in caplog.records)
    assert "rigctld VFO discovery reply=" in messages
    assert "rigctld ignoring duplicate VFO token='Main'" in messages
    assert "rigctld VFO discovery accepted=" in messages
    assert "active VFO selected='Main'" in messages


def test_rigctld_preserves_mixed_case_vfo_names_in_commands():
    cat = FakeRigctld(("Sub", "Main", "MEM"), active_reply="Main")
    cat.replies.update(
        {
            "f Main": "get_freq: Main\nFrequency: 14030000\nRPRT 0\n",
            "f Sub": "get_freq: Sub\nFrequency: 7035000\nRPRT 0\n",
            "m Main": "get_mode: Main\nMode: CW\nPassband: 500\nRPRT 0\n",
            "m Sub": "get_mode: Sub\nMode: LSB\nPassband: 2400\nRPRT 0\n",
        }
    )
    assert [d.id for d in cat.discover_vfos()] == ["Main", "Sub", "MEM"]
    cat.commands.clear()

    assert cat.set_active_vfo("Sub") is True
    assert cat.get_active_vfo() == "Sub"
    assert cat.get_vfo("Sub") == "7035000"
    assert cat.get_mode("Sub") == "LSB"
    assert cat.get_bw("Sub") == "2400"
    assert cat.set_vfo("21074000", "Sub") is True
    assert cat.set_mode("USB", "Sub") is True
    assert cat.commands == [
        "V Sub",
        "v",
        "f Sub",
        "m Sub",
        "F Sub 21074000",
        "M Sub USB -1",
    ]


def test_rigctld_rejects_none_replies_for_unknown_vfo():
    cat = FakeRigctld(("Main", "Sub"), active_reply="Main")
    cat.replies["f Sub"] = "get_freq: None\nFrequency: 14030000\nRPRT 0\n"
    cat.replies["m Sub"] = "get_mode: None\nMode: CW\nPassband: 500\nRPRT 0\n"
    cat.discover_vfos()
    assert cat.get_vfo("Sub") == ""
    assert cat.get_mode("Sub") == ""


def test_rigctld_sync_uses_all_discovered_sibling_vfos():
    cat = FakeRigctld(("VFOA", "VFOB", "VFOC"))
    cat.discover_vfos()
    cat.commands.clear()
    cat.set_sync_vfos(True)
    assert "\\set_func VFOA SYNC 1" in cat.commands
    assert "F VFOB 14030000" in cat.commands
    assert "F VFOC 14030000" in cat.commands

    cat.commands.clear()
    cat.set_vfo("14200000")
    assert [command for command in cat.commands if command != "v"] == [
        "F VFOA 14200000",
        "F VFOB 14200000",
        "F VFOC 14200000",
    ]


def test_rigctld_rejects_unknown_target():
    cat = FakeRigctld()
    cat.discover_vfos()
    with pytest.raises(KeyError):
        cat.get_vfo("Z")


class FakeFlrigRig:
    def __init__(self, two_vfo=True):
        self.two_vfo = two_vfo
        self.active = "A"
        self.freqs = {"A": "14030000", "B": "7035000"}
        self.modes = {"A": "CW", "B": "LSB"}
        self.bws = {"A": [500, 1000], "B": [2400, 3000]}
        self.calls = []

    def get_AB(self):
        self.calls.append(("get_AB",))
        return self.active

    def set_AB(self, vfo):
        self.calls.append(("set_AB", vfo))
        self.active = vfo
        return True

    def get_vfo(self):
        return self.freqs[self.active]

    def get_mode(self):
        return self.modes[self.active]

    def get_bw(self):
        return self.bws[self.active]

    def set_frequency(self, freq):
        self.calls.append(("set_frequency", freq))
        self.freqs[self.active] = str(int(freq))
        return True

    def set_mode(self, mode):
        self.calls.append(("set_mode", mode))
        self.modes[self.active] = mode
        return True

    def __getattr__(self, name):
        for prefix in ("get_vfo", "set_vfo", "get_mode", "set_mode", "get_bw"):
            if name.startswith(prefix):
                suffix = name[len(prefix) :]
                if suffix in ("A", "B"):
                    if not self.two_vfo:
                        raise AttributeError(name)
                    if prefix == "get_vfo":
                        return lambda: self.freqs[suffix]
                    if prefix == "get_mode":
                        return lambda: self.modes[suffix]
                    if prefix == "get_bw":
                        return lambda: self.bws[suffix]
                    if prefix == "set_vfo":
                        return lambda value: self._set_vfo(suffix, value)
                    if prefix == "set_mode":
                        return lambda value: self._set_mode(suffix, value)
        raise AttributeError(name)

    def _set_vfo(self, suffix, value):
        self.calls.append((f"set_vfo{suffix}", value))
        self.freqs[suffix] = str(int(value))
        return True

    def _set_mode(self, suffix, value):
        self.calls.append((f"set_mode{suffix}", value))
        self.modes[suffix] = value
        return True


def _flrig_cat(rig):
    cat = FlrigCAT.__new__(FlrigCAT)
    cat.interface = "flrig"
    cat.host = "127.0.0.1"
    cat.port = 12345
    cat.online = True
    cat.server = type("Server", (), {"rig": rig})()
    cat._vfo_descriptors = []
    cat._vfo_ids = set()
    cat._two_vfo = False
    cat._can_select_vfo = False
    return cat


def test_flrig_discovers_and_targets_two_vfos():
    rig = FakeFlrigRig()
    cat = _flrig_cat(rig)
    descriptors = cat.discover_vfos()
    assert [descriptor.id for descriptor in descriptors] == ["A", "B"]
    assert all(descriptor.can_read_inactive for descriptor in descriptors)
    assert all(descriptor.can_write_inactive for descriptor in descriptors)
    assert all(descriptor.can_select for descriptor in descriptors)
    assert cat.get_active_vfo() == "A"
    assert cat.get_vfo("B") == "7035000"
    assert cat.get_mode("B") == "LSB"
    assert cat.get_bw("B") == 2400

    rig.calls.clear()
    assert cat.set_vfo("21074000", "B") is True
    assert cat.set_mode("USB", "B") is True
    assert rig.calls == [("set_vfoB", 21074000.0), ("set_modeB", "USB")]
    assert cat.get_active_vfo() == "A"
    assert rig.freqs["A"] == "14030000"

    assert cat.set_active_vfo("B") is True
    assert rig.calls[-1] == ("set_AB", "B")
    assert cat.get_active_vfo() == "B"


def test_flrig_without_vfo_b_api_falls_back_to_one_logical_vfo():
    rig = FakeFlrigRig(two_vfo=False)
    cat = _flrig_cat(rig)
    assert cat.discover_vfos() == [
        VfoDescriptor(
            "A",
            "VFO A",
            can_read_inactive=False,
            can_write_inactive=False,
            can_select=False,
        )
    ]
    assert cat.get_active_vfo() == "A"
    assert cat.get_vfo() == "14030000"
    assert cat.set_vfo("7050000") is True
    assert rig.freqs["A"] == "7050000"
    assert cat.set_active_vfo("A") is False
    with pytest.raises(KeyError):
        cat.get_vfo("B")


def test_tci_discovers_transceivers_and_vfo_channels():
    client = TCIClient("127.0.0.1", 50001, autostart=False)
    client.handle_frame("trx_count", ["2"])
    client.handle_frame("ready", [])
    client.handle_frame("vfo", ["0", "0", "14030000"])
    client.handle_frame("vfo", ["0", "1", "7035000"])
    client.handle_frame("vfo", ["1", "0", "21074000"])
    client.handle_frame("vfo", ["1", "1", "50313000"])
    client.handle_frame("modulation", ["1", "usb"])
    client.handle_frame("rx_filter_band", ["1", "-1200", "1200"])

    cat = TciCAT.__new__(TciCAT)
    cat.interface = "tci"
    cat.host = "127.0.0.1"
    cat.port = 50001
    cat.client = client

    descriptors = cat.discover_vfos()
    assert [descriptor.id for descriptor in descriptors] == [
        "0:0",
        "0:1",
        "1:0",
        "1:1",
    ]
    assert [descriptor.label for descriptor in descriptors] == [
        "VFO A",
        "VFO B",
        "TRX 2 VFO A",
        "TRX 2 VFO B",
    ]
    assert all(not descriptor.can_select for descriptor in descriptors)
    assert cat.get_active_vfo() == "0:0"
    assert cat.set_active_vfo("0:1") is False
    assert cat.get_vfo("0:1") == "7035000"
    assert cat.get_vfo("1:1") == "50313000"
    assert cat.get_mode("1:0") == "USB"
    assert cat.get_bw("1:1") == "2400"

    sent = []
    client.send_requested.connect(sent.append)
    sent.clear()
    assert cat.set_vfo("21080000", "1:1") is True
    assert cat.set_mode("CW", "1:0") is True
    assert sent == ["vfo:1,1,21080000;", "modulation:1,cw;"]
    with pytest.raises(KeyError):
        cat.get_vfo("2:0")


def test_tci_client_cache_separates_channels_and_transceivers(app):
    client = TCIClient("127.0.0.1", 50001, autostart=False)
    client.handle_frame("trx_count", ["2"])
    client.handle_frame("vfo", ["0", "0", "14030000"])
    client.handle_frame("vfo", ["0", "1", "7035000"])
    client.handle_frame("vfo", ["1", "0", "21074000"])
    client.handle_frame("mode_unused", [])
    client.handle_frame("modulation", ["0", "cw"])
    client.handle_frame("modulation", ["1", "usb"])
    client.handle_frame("rx_filter_band", ["0", "-500", "500"])
    client.handle_frame("rx_filter_band", ["1", "0", "2400"])
    client.handle_frame("trx", ["1", "true"])

    assert client.get("vfo") == "14030000"
    assert client.get_vfo(0, 1) == "7035000"
    assert client.get_vfo(1, 0) == "21074000"
    assert client.get_mode(0) == "CW"
    assert client.get_mode(1) == "USB"
    assert client.get_bw(1) == "2400"
    assert client.get_ptt(1) == "1"
    assert client.get_trx_count() == 2
    assert client.get_vfo_channels() == [(0, 0), (0, 1), (1, 0)]

    client.clear_state()
    assert client.get_vfo(0, 1) == ""
    assert client.get_mode(1) == ""
    assert client.get_bw(1) == ""
    assert client.get_ptt(1) == "0"
    assert client.get_trx_count() == 2
