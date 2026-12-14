"""The default Cabrillo mode mapping for the internal modes."""

from types import SimpleNamespace

import pytest

from not1mm.lib.contest import default_cabrillo_mode, load_contest


@pytest.mark.parametrize(
    "mode, expected",
    [
        ("CW", "CW"),
        ("CW-U", "CW"),
        ("CW-L", "CW"),
        ("CW-R", "CW"),
        ("CWR", "CW"),
        ("SSB", "PH"),
        ("USB", "PH"),
        ("LSB", "PH"),
        ("AM", "PH"),
        ("FM", "PH"),
        ("NFM", "PH"),
        ("RTTY", "RY"),
        ("RTTY-R", "RY"),
        ("PSK", "PS"),
        ("PSK31", "PS"),
        ("PSK63", "PS"),
        ("PSK125", "PS"),
        ("BPSK31", "PS"),
        ("FT8", "DG"),
        ("FT4", "DG"),
        ("DIGI", "DG"),
        ("USB-D", "DG"),
        ("LSB-D", "DG"),
        ("PKTUSB", "DG"),
        ("", ""),
    ],
)
def test_default_cabrillo_mode(mode, expected):
    assert default_cabrillo_mode(mode) == expected


@pytest.mark.parametrize(
    "plugin",
    [
        "arrl_vhf_jan",
        "arrl_vhf_jun",
        "arrl_vhf_sep",
        "cq_ww_vhf",
        "vhf_sprint",
        "nac_vhf",
        "darc_vhf",
        "fd_srr",
        "ta_vhf_uhf_contest",
    ],
)
def test_vhf_contests_keep_fm_as_its_own_mode(plugin):
    contest = load_contest(plugin, SimpleNamespace())
    assert contest.cabrillo_mode("FM") == "FM"


@pytest.mark.parametrize(
    "plugin",
    [
        "arrl_10m",
        "ari_40_80",
        "es_ll_kv",
        "qso_party_rst",
        "qso_party_sn",
        "ca_qso_party",
        "darc_schwaben",
        "john_moyle_field_day",
        "arrl_field_day",
        "winter_field_day",
        "wia_remembrance",
    ],
)
def test_hf_contests_write_fm_as_phone(plugin):
    contest = load_contest(plugin, SimpleNamespace())
    assert contest.cabrillo_mode("FM") == "PH"
