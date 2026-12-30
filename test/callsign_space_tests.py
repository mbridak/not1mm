"""The callsign box ended by SPACE: commands and the spot near the VFO."""

from types import MethodType, SimpleNamespace

from not1mm.logentry import LogEntry


class FakeCallsign:
    def __init__(self, text=""):
        self._text = text

    def text(self):
        return self._text

    def setText(self, text):  # noqa: N802
        self._text = text


def _main(text="", spot_near=""):
    callsign = FakeCallsign(text)

    def dockwidget_message(_self, packet):
        if packet.get("cmd") == "CHANGECALL":
            _self.callsign.setText(packet.get("call", ""))

    main = SimpleNamespace(
        callsign=callsign,
        spot_near=spot_near,
        focused=False,
        modes=[],
    )
    main.dockwidget_message = MethodType(dockwidget_message, main)
    main.change_mode = main.modes.append
    main.is_floatable = lambda _text: False
    entry = LogEntry(main)
    entry.bind_view(main)
    entry.next_field = SimpleNamespace(setFocus=lambda: setattr(main, "focused", True))
    main.grab_spot = entry.grab_spot
    main.callsign_command = entry.callsign_command
    return main


def test_a_mode_in_the_callsign_still_runs():
    main = _main("cw")
    main.callsign_command()
    assert main.modes == ["CW"]
    assert main.focused is False


def test_an_empty_callsign_takes_the_spot_near_the_vfo():
    main = _main(spot_near="DL1ABC")
    main.callsign_command()
    assert main.callsign.text() == "DL1ABC"
    assert main.focused is True


def test_a_cq_marker_is_not_grabbed():
    main = _main(spot_near="CQ")
    main.callsign_command()
    assert main.callsign.text() == ""
    assert main.focused is True


def test_an_empty_callsign_without_a_spot_just_advances():
    main = _main()
    main.callsign_command()
    assert main.focused is True
    assert main.callsign.text() == ""
