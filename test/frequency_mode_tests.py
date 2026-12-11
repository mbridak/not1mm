"""The CW / digital / SSB sub-bands and the mode fallback."""

import pytest

from not1mm.lib.ham_utility import BANDS, mode_from_freq


@pytest.mark.parametrize(
    "freq, expected",
    [
        (1_830.0, "CW"),
        (1_835.0, "CW"),
        (1_840.0, "SSB"),
        (3_530.0, "CW"),
        (3_590.0, "DIGI"),
        (3_700.0, "SSB"),
        (7_010.0, "CW"),
        (7_045.0, "DIGI"),
        (7_100.0, "SSB"),
        (14_010.0, "CW"),
        (14_070.0, "DIGI"),
        (14_099.0, "DIGI"),
        (14_100.0, "SSB"),
        (14_300.0, "SSB"),
        (10_120.0, "CW"),
        (10_140.0, "DIGI"),
        (50_100.0, ""),
    ],
)
def test_mode_from_freq(freq, expected):
    assert mode_from_freq(freq) == expected


def test_band_edges_are_inside_the_band():
    for band in BANDS:
        if band.cw_edge:
            assert band.start <= band.cw_edge < band.end, band.name
        if band.ssb_edge:
            assert band.start < band.ssb_edge <= band.end, band.name
            assert band.cw_edge < band.ssb_edge, band.name
