"""The main window's FT8 callback resolves the current log entry."""

from types import SimpleNamespace

from not1mm.__main__ import MainWindow


def test_fldigi_qso_routes_through_the_entry_aware_ft8_wrapper():
    entry = object()
    routed = []
    contest = SimpleNamespace(
        SupportsFT8=True,
        set_self=lambda: None,
        ft8_handler=lambda passed_entry, packet: routed.append((passed_entry, packet)),
    )
    host = SimpleNamespace(
        contest=contest,
        log_entry=entry,
        ft8_handler=lambda packet: MainWindow.ft8_handler(host, packet),
    )

    MainWindow.fldigi_qso(
        host,
        "<CALL:4>DL2DSL<MODE:3>RTTY<FREQ:8>7.029500<EOR>",
    )

    assert len(routed) == 1
    passed_entry, packet = routed[0]
    assert passed_entry is entry
    assert packet["CALL"] == "DL2DSL"
    assert packet["MODE"] == "RTTY"
