"""Turning a cluster ``DX de`` line into a spot for the spots store."""

from types import SimpleNamespace

from PyQt6.QtCore import QUrl

from not1mm.clusterwindow import (
    ClusterWindow,
    parse_cluster_spot,
    parse_spot_href,
    spot_href,
)


def test_parse_cluster_spot_reads_the_line():
    spot = parse_cluster_spot("DX de K1ABC: 14020.0 DL2XYZ CW 599 1234Z")
    assert spot["spotter"] == "K1ABC:"
    assert spot["freq"] == 14020.0
    assert spot["dx"] == "DL2XYZ"
    assert spot["comment"] == "CW 599"
    assert spot["ts"]


def test_parse_cluster_spot_leaves_out_the_trailing_time():
    spot = parse_cluster_spot("DX de K1ABC: 14020.0 DL2XYZ 1234Z")
    assert spot["comment"] == ""


def test_parse_cluster_spot_rejects_a_bad_frequency():
    assert parse_cluster_spot("DX de K1ABC: notafreq DL2XYZ CW 1234Z") is None


def test_parse_cluster_spot_rejects_a_short_line():
    assert parse_cluster_spot("DX de K1ABC:") is None


def test_spot_href_round_trips_through_a_qurl():
    href = spot_href({"callsign": "VP2E/W1ABC", "freq": 14020.0})
    assert parse_spot_href(QUrl(href).toString()) == {
        "cmd": "TUNE",
        "freq": 14020.0,
        "spot": "VP2E/W1ABC",
    }


def test_parse_spot_href_rejects_other_links():
    assert parse_spot_href("https://example.com/") is None
    assert parse_spot_href("spot:notafreq:DL2XYZ") is None
    assert parse_spot_href("spot:14020.0:") is None


def test_spot_clicked_emits_tune():
    emitted = []
    window = SimpleNamespace(message=SimpleNamespace(emit=emitted.append))
    ClusterWindow._spot_clicked(window, QUrl("spot:14020.0:DL2XYZ"))
    assert emitted == [{"cmd": "TUNE", "freq": 14020.0, "spot": "DL2XYZ"}]


def test_spot_clicked_ignores_other_links():
    emitted = []
    window = SimpleNamespace(message=SimpleNamespace(emit=emitted.append))
    ClusterWindow._spot_clicked(window, QUrl("https://example.com/"))
    assert emitted == []
