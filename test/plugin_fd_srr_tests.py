"""Tests for the SRR Field Day (FD-SRR) and VHF-TOUR rules.

Rules:
  https://srr.ru/wp-content/uploads/2026/06/Reglament_CHR_PD_UKV_2026.pdf
REG1TEST EDI sample (another SRR-family contest, format reference):
  https://hamradiors.org/wp-content/uploads/2026/08/VHF-CUP-SRRS-2026-rules-eng.pdf

The exchange, the per-band serial and the per-kilometre scoring are pinned by
the corpus logs in ``not1mm/contest/fd_srr`` and ``not1mm/contest/vhf_tour``;
this file pins the band factors and the locator helper.
"""

from __future__ import annotations

import pytest

from not1mm.plugins.fd_srr import get_band_mult, large_square
from not1mm.plugins.vhf_tour import Contest as VhfTour


@pytest.mark.parametrize(
    "band,mult",
    [
        ("2m", 1),
        ("70cm", 2),
        ("23cm", 4),
        ("6cm", 6),
        ("3cm", 6),
        ("1.25cm", 6),
        # the same bands as the canonical MHz values DXLOG.Band stores
        ("144.0", 1),
        ("432.0", 2),
        ("1296.0", 4),
        ("5760.0", 6),
        ("10368.0", 6),
        ("24000.0", 6),
        ("", 1),
    ],
)
def test_band_multiplier(band, mult):
    assert get_band_mult(band) == mult


@pytest.mark.parametrize(
    "grid,square",
    [
        ("JO70AA", "JO70"),
        ("jn49", "JN49"),
        ("JO7", ""),
        ("", ""),
    ],
)
def test_large_square(grid, square):
    assert large_square(grid) == square


def test_vhf_tour_uses_its_own_edi_name():
    assert VhfTour.EdiName == "VHF-TOUR"
