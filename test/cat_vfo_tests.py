"""The CAT VFO contract, FakeCAT discovery and the single-VFO fallback."""

import pytest

from not1mm.lib.cat_fake import FakeCAT
from not1mm.lib.cat_interface import CAT
from not1mm.lib.vfo import VfoDescriptor


class OneVfoCAT(CAT):
    """A backend with no discovery or active selection."""

    def __init__(self):
        super().__init__("127.0.0.1", 0)
        self.freq = "14030000"

    def get_vfo(self, vfo_id=None):
        self._validate_target(vfo_id)
        return self.freq

    def set_vfo(self, freq, vfo_id=None):
        self._validate_target(vfo_id)
        self.freq = str(freq)
        return True


def test_fake_discovers_two_capable_vfos():
    cat = FakeCAT("127.0.0.1", 0)
    descriptors = cat.discover_vfos()
    assert descriptors == [
        VfoDescriptor(
            "A",
            "VFO A",
            can_read_inactive=True,
            can_write_inactive=True,
            can_select=True,
        ),
        VfoDescriptor(
            "B",
            "VFO B",
            can_read_inactive=True,
            can_write_inactive=True,
            can_select=True,
        ),
    ]
    assert cat.get_active_vfo() == "A"


def test_fake_vfos_have_independent_initial_state():
    cat = FakeCAT("127.0.0.1", 0)
    assert cat.get_vfo() == cat.get_vfo("A") == "14032000"
    assert cat.get_mode() == cat.get_mode("A") == "CW"
    assert cat.get_bw() == cat.get_bw("A") == "500"
    assert cat.get_vfo("B") == "7035000"
    assert cat.get_mode("B") == "LSB"
    assert cat.get_bw("B") == "2400"


def test_fake_targets_inactive_vfo_without_changing_active_one():
    cat = FakeCAT("127.0.0.1", 0)
    assert cat.set_vfo("21074000", "B") is True
    assert cat.set_mode("USB", "B") is True
    assert cat.set_bw("1800", "B") is True

    assert cat.get_active_vfo() == "A"
    assert cat.get_vfo() == "14032000"
    assert cat.get_mode() == "CW"
    assert cat.get_bw() == "500"
    assert cat.get_vfo("B") == "21074000"
    assert cat.get_mode("B") == "USB"
    assert cat.get_bw("B") == "1800"
    assert cat.fake_radio["vfo"] == "14032000"
    assert cat.fake_radio["mode"] == "CW"


def test_fake_active_selection_switches_no_args_target_without_mutating_vfos():
    cat = FakeCAT("127.0.0.1", 0)
    before_a = (cat.get_vfo("A"), cat.get_mode("A"), cat.get_bw("A"))
    before_b = (cat.get_vfo("B"), cat.get_mode("B"), cat.get_bw("B"))

    assert cat.set_active_vfo("B") is True
    assert cat.get_active_vfo() == "B"
    assert cat.get_vfo() == before_b[0]
    assert cat.get_mode() == before_b[1]
    assert cat.get_bw() == before_b[2]
    assert cat.fake_radio["vfo"] == before_b[0]
    assert cat.fake_radio["mode"] == before_b[1]
    assert cat.fake_radio["bw"] == before_b[2]

    assert cat.set_active_vfo("A") is True
    assert (cat.get_vfo("A"), cat.get_mode("A"), cat.get_bw("A")) == before_a
    assert (cat.get_vfo("B"), cat.get_mode("B"), cat.get_bw("B")) == before_b


def test_fake_writes_active_vfo_through_old_scalar_view():
    cat = FakeCAT("127.0.0.1", 0)
    cat.set_vfo("14200000")
    cat.set_mode("USB")
    cat.set_bw("1200")
    assert cat.fake_radio["vfo"] == "14200000"
    assert cat.fake_radio["mode"] == "USB"
    assert cat.fake_radio["bw"] == "1200"


@pytest.mark.parametrize(
    "call",
    [
        lambda cat: cat.get_vfo("Z"),
        lambda cat: cat.get_mode("Z"),
        lambda cat: cat.get_bw("Z"),
        lambda cat: cat.set_vfo("14000000", "Z"),
        lambda cat: cat.set_mode("CW", "Z"),
        lambda cat: cat.set_bw("500", "Z"),
        lambda cat: cat.set_active_vfo("Z"),
    ],
)
def test_fake_rejects_unknown_vfo_ids(call):
    with pytest.raises(KeyError):
        call(FakeCAT("127.0.0.1", 0))


def test_backend_without_discovery_exposes_one_logical_vfo():
    cat = OneVfoCAT()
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
    assert cat.get_vfo() == cat.get_vfo("A") == "14030000"
    assert cat.set_vfo("7035000", "A") is True
    assert cat.get_vfo() == "7035000"
    assert cat.set_active_vfo("A") is False
    assert cat.set_bw("500") is False


def test_backend_without_discovery_rejects_other_targets():
    cat = OneVfoCAT()
    with pytest.raises(KeyError):
        cat.get_vfo("B")
    with pytest.raises(KeyError):
        cat.set_vfo("7035000", "B")
