"""The report and exchange increment actions, on declared entry boxes."""

from __future__ import annotations

from types import SimpleNamespace

from not1mm import actions


class FakeEdit:
    def __init__(self, text="", focused=False):
        self._text = text
        self._focused = focused
        self._position = 0

    def text(self):
        return self._text

    def setText(self, text):  # noqa: N802 -- Qt spelling
        self._text = text

    def hasFocus(self):  # noqa: N802 -- Qt spelling
        return self._focused

    def cursorPosition(self):  # noqa: N802 -- Qt spelling
        return self._position

    def setCursorPosition(self, position):  # noqa: N802 -- Qt spelling
        self._position = position


def parent(*, reports=(), extras=()):
    fields = SimpleNamespace(report_edits=lambda: reports)
    entry = SimpleNamespace(fields=fields, extra_edits=lambda: extras)
    return SimpleNamespace(), entry


def test_the_focused_report_is_incremented():
    sent = FakeEdit("579", focused=True)
    received = FakeEdit("579")
    actions.RST_INCR(*parent(reports=(sent, received)))
    assert sent.text() == "589"
    assert received.text() == "579"


def test_the_received_report_is_the_fallback():
    sent = FakeEdit("579")
    received = FakeEdit("579")
    actions.RST_INCR(*parent(reports=(sent, received)))
    assert sent.text() == "579"
    assert received.text() == "589"


def test_a_single_report_box_is_used():
    sent = FakeEdit("579")
    actions.RST_INCR(*parent(reports=(sent,)))
    assert sent.text() == "589"


def test_no_report_boxes_do_nothing():
    actions.RST_INCR(*parent(reports=()))


def test_the_focused_exchange_box_is_incremented():
    sent_nr = FakeEdit("001", focused=True)
    received_nr = FakeEdit("042")
    actions.EXCH_INCR(*parent(extras=(sent_nr, received_nr)))
    assert sent_nr.text() == "002"
    assert received_nr.text() == "042"


def test_the_last_exchange_box_is_the_fallback():
    sent_nr = FakeEdit("001")
    received_nr = FakeEdit("042")
    actions.EXCH_INCR(*parent(extras=(sent_nr, received_nr)))
    assert sent_nr.text() == "001"
    assert received_nr.text() == "043"


def test_a_non_numeric_exchange_is_left_alone():
    exchange = FakeEdit("ORG")
    actions.EXCH_INCR(*parent(extras=(exchange,)))
    assert exchange.text() == "ORG"


def test_no_exchange_boxes_do_nothing():
    actions.EXCH_INCR(*parent(extras=()))


class FakeRadio:
    def __init__(self, vfos):
        self.vfos = list(vfos)
        self.active_vfo = self.vfos[0] if self.vfos else None
        self.selected = []

    def select_vfo(self, vfo):
        self.selected.append(vfo)
        self.active_vfo = vfo


def test_vfo_a_and_b_select_the_corresponding_vfo():
    radio = FakeRadio(("a", "b", "c"))
    main = SimpleNamespace(rig_control=radio)
    entry = SimpleNamespace()

    actions.VFO_B(main, entry)
    actions.VFO_A(main, entry)

    assert radio.selected == ["b", "a"]
    assert radio.active_vfo == "a"


def test_vfo_toggle_switches_between_the_first_two_vfos():
    radio = FakeRadio(("a", "b"))
    main = SimpleNamespace(rig_control=radio)
    entry = SimpleNamespace()

    actions.VFO_TOGGLE(main, entry)
    assert radio.active_vfo == "b"
    actions.VFO_TOGGLE(main, entry)
    assert radio.active_vfo == "a"

    radio.active_vfo = "other"
    actions.VFO_TOGGLE(main, entry)
    assert radio.active_vfo == "a"


def test_vfo_actions_ignore_missing_radio_or_second_vfo():
    entry = SimpleNamespace()
    actions.VFO_A(SimpleNamespace(rig_control=None), entry)
    actions.VFO_B(SimpleNamespace(rig_control=None), entry)
    actions.VFO_TOGGLE(SimpleNamespace(rig_control=None), entry)

    radio = FakeRadio(("a",))
    main = SimpleNamespace(rig_control=radio)
    actions.VFO_B(main, entry)
    actions.VFO_TOGGLE(main, entry)
    assert radio.selected == []


def test_every_action_takes_entry_as_the_second_argument():
    import inspect

    for name, action in vars(actions).items():
        if not (name.isupper() and not name.startswith("_") and callable(action)):
            continue
        parameters = list(inspect.signature(action).parameters)
        assert parameters[:2] == ["self", "entry"], (name, parameters)
