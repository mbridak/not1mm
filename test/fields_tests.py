"""The entry-window boxes: the declaration, and the widgets built from it."""

from __future__ import annotations

import os

import pytest

# The widget tests below are the only ones that need a QApplication; keep them
# headless wherever the suite runs.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6 import QtWidgets
from PyQt6.QtGui import QFont

from not1mm.lib.contest import PLUGIN_PATH, ContestBase, load_contest
from not1mm.lib.fields import (
    DEFAULT_ENTRY_WINDOW,
    FIELD_SPECS,
    Fields,
    parse_entry_window_info,
)


class Parent:
    """Only what load_contest() needs; entry_boxes() never touches it."""


def plugin_names():
    return sorted(
        path.stem
        for path in PLUGIN_PATH.glob("*.py")
        if path.stem not in {"__init__", "base"}
    )


# -- the parsed declaration -------------------------------------------------


def test_n1mm_style_name_width_pairs():
    boxes = parse_entry_window_info(DEFAULT_ENTRY_WINDOW)
    assert [(box.spec.name, box.width) for box in boxes] == [
        ("SNTText", 450),
        ("RCVText", 450),
        ("SntNrText", 625),
        ("RcvNrText", 625),
    ]


def test_unknown_box_is_rejected():
    with pytest.raises(ValueError, match="unknown box"):
        parse_entry_window_info(("SentText", 450))


def test_odd_list_is_rejected():
    with pytest.raises(ValueError, match="name/width pairs"):
        parse_entry_window_info(("SNTText", 450, "RCVText"))


def test_duplicate_box_is_rejected():
    with pytest.raises(ValueError, match="declared twice"):
        parse_entry_window_info(("SNTText", 450, "SNTText", 450))


def test_all_udc_boxes_have_their_defaults():
    assert set(FIELD_SPECS) == {
        "SNTText",
        "RCVText",
        "SntNrText",
        "RcvNrText",
        "Exchange1Text",
        "MiscText",
        "SectText",
        "GridSquareText",
        "NameText",
        "CommentText",
    }
    assert FIELD_SPECS["CommentText"].space_advances is False
    assert FIELD_SPECS["CommentText"].max_length == 60


# -- the legacy description, against the pre-refactor snapshot --------------


def test_every_plugin_now_declares_its_entry_window():
    """The migration is complete: no plugin is left on the old description."""
    for plugin in plugin_names():
        assert load_contest(plugin, Parent()).EntryWindowInfo is not None, plugin


@pytest.fixture(scope="module")
def app():
    instance = QtWidgets.QApplication.instance()
    return instance or QtWidgets.QApplication([])


@pytest.fixture
def window(app):
    container = QtWidgets.QWidget()
    layout = QtWidgets.QHBoxLayout(container)
    callsign_frame = QtWidgets.QFrame(container)
    callsign_frame.setObjectName("CallSignTextFrame")
    QtWidgets.QLabel("Callsign", callsign_frame).setObjectName("CallSignTextLabel")
    callsign = QtWidgets.QLineEdit(callsign_frame)
    callsign.setObjectName("CallSignText")
    callsign.setFont(QFont("JetBrains Mono", 20))
    layout.addWidget(callsign_frame, 900)
    yield layout, callsign_frame
    container.deleteLater()


def test_callsign_replaces_the_designer_placeholder(app, window):
    """The callsign is built with the row, after everything main.ui made."""
    layout, placeholder = window
    placeholder_edit = placeholder.findChild(QtWidgets.QLineEdit, "CallSignText")
    fields = Fields(layout, placeholder)
    assert fields.callsign_frame is not placeholder
    assert fields.callsign_frame.objectName() == "CallSignTextFrame"
    assert fields.callsign is not placeholder_edit
    assert layout.itemAt(0).widget() is fields.callsign_frame


def test_entry_font_follows_the_designer_box(app, window):
    """main.ui's font is carried to every box, including the rebuilt callsign."""
    layout, placeholder = window
    fields = Fields(layout, placeholder)
    for edit in (fields.callsign, fields.SNTText, fields.RcvNrText):
        assert edit.font().family() == "JetBrains Mono"
        assert edit.font().pointSize() == 20


def test_fields_build_the_declared_boxes_in_order(app, window):
    layout, callsign_frame = window
    fields = Fields(layout, callsign_frame)
    boxes = parse_entry_window_info(
        ("Exchange1Text", 800, "SectText", 400, "GridSquareText", 600)
    )
    assert fields.configure(boxes) is True

    assert fields.callsign.objectName() == "CallSignText"
    assert fields.CallSignText is fields.callsign
    assert fields.edit("CallSignText") is fields.callsign
    assert [field.name for field in fields] == [
        "Exchange1Text",
        "SectText",
        "GridSquareText",
    ]
    assert fields.display_order()[0] is fields.callsign
    # The named handle the rest of the application uses.
    assert fields.Exchange1Text is fields.edit("Exchange1Text")
    with pytest.raises(AttributeError):
        fields.MiscText
    # The containing layout: callsign first, then the declared boxes.
    assert [
        layout.itemAt(index).widget().objectName() for index in range(layout.count())
    ] == [
        "CallSignTextFrame",
        "Exchange1TextFrame",
        "SectTextFrame",
        "GridSquareTextFrame",
    ]


def test_fields_apply_labels_widths_and_lengths(app, window):
    layout, callsign_frame = window
    fields = Fields(layout, callsign_frame)
    boxes = parse_entry_window_info(("CommentText", 1695, "NameText", 855))
    boxes[0].label = "Remarks"
    boxes[0].accessible = "Remarks"
    fields.configure(boxes)

    # N1MM's maxima are metadata; the old window never truncated, and a grid
    # or a free-form exchange can be longer than the box's N1MM name suggests.
    assert fields.CommentText.maxLength() > 60
    assert fields.NameText.maxLength() > 20
    assert fields.field("CommentText").label.text() == "Remarks"
    assert fields.CommentText.accessibleName() == "Remarks"
    assert layout.stretch(1) == 1695
    assert layout.stretch(2) == 855


def test_blank_frame_labels_fall_back_to_the_box_labels(app, window):
    class Contest(ContestBase):
        EntryWindowInfo = DEFAULT_ENTRY_WINDOW
        FrameText = ("Sent", "", "Serial", "")

    layout, callsign_frame = window
    fields = Fields(layout, callsign_frame)
    fields.configure(Contest(None).entry_boxes())
    assert [field.label.text() for field in fields] == [
        "Sent",
        "RCV",
        "Serial",
        "RcvNR",
    ]


def test_rebuild_keeps_the_callsign_and_the_same_row_keeps_its_text(app, window):
    layout, callsign_frame = window
    fields = Fields(layout, callsign_frame)
    fields.configure(parse_entry_window_info(DEFAULT_ENTRY_WINDOW))
    fields.SntNrText.setText("42")
    callsign = fields.callsign

    # A different contest with the same boxes only relabels: not a rebuild.
    boxes = parse_entry_window_info(DEFAULT_ENTRY_WINDOW)
    boxes[2].label = "Serial"
    assert fields.configure(boxes) is False
    assert fields.SntNrText.text() == "42"
    assert fields.callsign is callsign

    # A different row rebuilds, and the callsign widget survives.
    assert fields.configure(parse_entry_window_info(("NameText", 855))) is True
    assert fields.callsign is callsign
    assert fields.names() == ("NameText",)
    assert fields.edit("SntNrText") is None


def test_callsign_info_label_is_separate_from_the_callsign_label(app, window):
    layout, callsign_frame = window
    fields = Fields(layout, callsign_frame)
    fields.configure(parse_entry_window_info(DEFAULT_ENTRY_WINDOW))

    assert fields.callsign_label.text() == "Callsign"
    assert fields.callsign_info_label.text() == ""

    fields.set_callsign_info("Mike", "CA")
    assert fields.callsign_label.text() == "Callsign"
    assert fields.callsign_info_label.text() == " - Mike, CA"

    fields.set_callsign_info("Mike", "")
    assert fields.callsign_info_label.text() == " - Mike"

    fields.set_callsign_info("", "")
    assert fields.callsign_info_label.text() == ""


def test_cwt_history_prefill_survives_reapplication(app, window):
    """The cached prefill map keeps both CWT history fields on focus changes."""
    from types import SimpleNamespace

    from not1mm.lib import contact_info

    class Database:
        def fetch_previous_qso(self, call):
            return {}

        def fetch_call_history(self, call):
            return {"Call": call, "Name": "MIKE", "Exch1": "123"}

    parent = SimpleNamespace(
        pref={"use_call_history": True},
        database=Database(),
        radio_state={"vfoa": 7010000, "mode": "CW"},
    )
    contest = load_contest("cwt", parent)
    prefill, _mismatch, *_ = contact_info.recall_prefill_details(
        parent, contest, "K1ABC", band=7.0, mode="CW"
    )
    layout, callsign_frame = window
    fields = Fields(layout, callsign_frame)
    fields.configure(parse_entry_window_info(("NameText", 855, "Exchange1Text", 615)))

    fields.apply_prefill(prefill)
    fields.apply_prefill(prefill)

    assert fields.NameText.text() == "MIKE"
    assert fields.Exchange1Text.text() == "123"
    assert fields.field("NameText").user_filled is False
    assert fields.field("Exchange1Text").user_filled is False

    fields.apply_prefill({})
    assert fields.NameText.text() == ""
    assert fields.Exchange1Text.text() == ""


def test_prefill_fills_the_matching_column(app, window):
    layout, callsign_frame = window
    fields = Fields(layout, callsign_frame)
    fields.configure(parse_entry_window_info(DEFAULT_ENTRY_WINDOW))
    fields.apply_prefill({"SentNr": "001", "NR": "5"})
    assert fields.SntNrText.text() == "001"
    assert fields.RcvNrText.text() == "5"
    assert fields.field("SntNrText").user_filled is False
    assert "color: gray" in fields.SntNrText.styleSheet()


def test_prefill_can_name_the_box_instead_of_the_column(app, window):
    """A contest whose box column differs from the logged column names the box.

    CQ WW RTTY's zone box is N1MM's ``Exchange1Text``, but the log keeps the
    zone in ``ZN`` and the QTH in ``Exchange1``.
    """
    layout, callsign_frame = window
    fields = Fields(layout, callsign_frame)
    fields.configure(
        parse_entry_window_info(
            ("SNTText", 450, "RCVText", 450, "Exchange1Text", 615, "SectText", 600)
        )
    )
    fields.apply_prefill({"Exchange1Text": "5", "SectText": "CT"})
    assert fields.Exchange1Text.text() == "5"
    assert fields.SectText.text() == "CT"
    assert fields.field("Exchange1Text").user_filled is False


def test_a_disputed_prefill_is_orange(app, window):
    layout, callsign_frame = window
    fields = Fields(layout, callsign_frame)
    fields.configure(parse_entry_window_info(DEFAULT_ENTRY_WINDOW))
    fields.apply_prefill({"SentNr": "001"}, mismatched={"SentNr"})
    assert "color: orange" in fields.SntNrText.styleSheet()

    fields.field("SntNrText").edit.textEdited.emit("001")
    assert "color: orange" not in fields.SntNrText.styleSheet()


def test_user_edits_are_not_overwritten_by_prefill(app, window):
    layout, callsign_frame = window
    fields = Fields(layout, callsign_frame)
    fields.configure(parse_entry_window_info(DEFAULT_ENTRY_WINDOW))
    field = fields.field("SntNrText")
    fields.SntNrText.setText("007")
    field.edit.textEdited.emit("007")

    fields.apply_prefill({"SentNr": "001"})
    assert fields.SntNrText.text() == "007"
    assert field.user_filled is True
    assert "color: gray" not in fields.SntNrText.styleSheet()


def test_clearing_a_user_box_makes_it_prefillable_again(app, window):
    layout, callsign_frame = window
    fields = Fields(layout, callsign_frame)
    fields.configure(parse_entry_window_info(DEFAULT_ENTRY_WINDOW))
    field = fields.field("SntNrText")
    fields.SntNrText.setText("007")
    field.edit.textEdited.emit("007")
    fields.SntNrText.setText("")
    field.edit.textEdited.emit("")

    fields.apply_prefill({"SentNr": "001"})
    assert fields.SntNrText.text() == "001"
    assert field.user_filled is False


def test_a_new_call_updates_and_clears_managed_prefills(app, window):
    """The complete map replaces the old call's values, "" clearing a box."""
    layout, callsign_frame = window
    fields = Fields(layout, callsign_frame)
    fields.configure(parse_entry_window_info(DEFAULT_ENTRY_WINDOW))
    fields.apply_prefill({"SentNr": "001", "NR": "L16"})

    fields.apply_prefill({"SentNr": "002", "NR": ""})
    assert fields.SntNrText.text() == "002"
    assert fields.RcvNrText.text() == ""
    assert "color: gray" in fields.SntNrText.styleSheet()
    assert "color: gray" not in fields.RcvNrText.styleSheet()


def test_a_new_call_leaves_a_user_filled_box_alone(app, window):
    """A callsign change updates the empty boxes, not the operator's text."""
    layout, callsign_frame = window
    fields = Fields(layout, callsign_frame)
    fields.configure(parse_entry_window_info(DEFAULT_ENTRY_WINDOW))
    field = fields.field("SntNrText")
    fields.SntNrText.setText("007")
    field.edit.textEdited.emit("007")

    fields.apply_prefill({"SentNr": "002", "NR": "L16"})
    assert fields.SntNrText.text() == "007"
    assert fields.RcvNrText.text() == "L16"


def test_clear_resets_the_prefill_state(app, window):
    layout, callsign_frame = window
    fields = Fields(layout, callsign_frame)
    fields.configure(parse_entry_window_info(DEFAULT_ENTRY_WINDOW))
    fields.apply_prefill({"SentNr": "001"})
    fields.clear_exchange()
    fields.apply_prefill({"SentNr": "002"})
    assert fields.SntNrText.text() == "002"


def test_clear_exchange_keeps_reports_but_forgets_ownership(app, window):
    layout, callsign_frame = window
    fields = Fields(layout, callsign_frame)
    fields.configure(parse_entry_window_info(DEFAULT_ENTRY_WINDOW))
    report = fields.field("SNTText")
    fields.SNTText.setText("579")
    report.edit.textEdited.emit("579")
    assert report.user_filled is True

    fields.clear_exchange()
    assert fields.SNTText.text() == "579"
    assert report.user_filled is False


def test_prefill_grey_does_not_clobber_a_plugin_style(app, window):
    layout, callsign_frame = window
    fields = Fields(layout, callsign_frame)
    fields.configure(parse_entry_window_info(DEFAULT_ENTRY_WINDOW))
    fields.SNTText.setStyleSheet("background-color: #5c0000;")
    fields.apply_prefill({"SNT": "599"})
    assert "background-color: #5c0000;" in fields.SNTText.styleSheet()
    assert "color: gray" in fields.SNTText.styleSheet()
    fields.field("SNTText").edit.textEdited.emit("599")
    assert fields.SNTText.styleSheet() == "background-color: #5c0000;"


def test_entry_fields_upper_case_by_default_except_name_and_comment(app, window):
    layout, callsign_frame = window
    fields = Fields(layout, callsign_frame)
    fields.configure(
        parse_entry_window_info(
            (
                "SNTText",
                450,
                "RcvNrText",
                625,
                "MiscText",
                600,
                "NameText",
                855,
                "CommentText",
                1695,
            )
        )
    )
    for name, value in (
        ("SNTText", "599a"),
        ("RcvNrText", "abc"),
        ("MiscText", "mix"),
        ("NameText", "Alice"),
        ("CommentText", "Hello World"),
    ):
        getattr(fields, name).setText(value)
    assert fields.SNTText.text() == "599A"
    assert fields.RcvNrText.text() == "ABC"
    assert fields.MiscText.text() == "MIX"
    assert fields.NameText.text() == "Alice"
    assert fields.CommentText.text() == "Hello World"


def test_apply_upper_restores_each_fields_declared_case(app, window):
    layout, callsign_frame = window
    fields = Fields(layout, callsign_frame)
    fields.configure(parse_entry_window_info(("SNTText", 450, "NameText", 855)))
    fields.field("SNTText").set_upper(False)
    fields.field("NameText").set_upper(True)
    fields.SNTText.setText("abc")
    fields.NameText.setText("Alice")
    assert fields.SNTText.text() == "abc"
    assert fields.NameText.text() == "ALICE"

    fields.apply_upper()
    assert fields.SNTText.text() == "ABC"
    assert fields.NameText.text() == "Alice"
