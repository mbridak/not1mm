"""Turning a cluster ``DX de`` line into a spot for the spots store."""

from not1mm.clusterwindow import parse_cluster_spot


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
