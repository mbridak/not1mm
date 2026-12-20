"""The New/Edit Contest dialog's filtered band and mode choices."""

from __future__ import annotations

import pytest
from types import SimpleNamespace

from PyQt6 import QtCore, QtWidgets

from not1mm import fsutils
from not1mm.__main__ import MainWindow
from not1mm.lib.new_contest import NewContest


@pytest.fixture(scope="module")
def app():
    instance = QtWidgets.QApplication.instance()
    return instance or QtWidgets.QApplication([])


def _items(combo):
    return [combo.itemText(index) for index in range(combo.count())]


def test_dialog_is_modal_and_stays_on_top(app):
    dialog = NewContest(fsutils.APP_DATA_PATH)
    try:
        assert dialog.isModal() is True
        assert (
            dialog.windowModality()
            == QtCore.Qt.WindowModality.ApplicationModal
        )
        assert (
            dialog.windowFlags() & QtCore.Qt.WindowType.WindowStaysOnTopHint
        )
    finally:
        dialog.close()


def test_choices_follow_the_selected_contest(app):
    dialog = NewContest(fsutils.APP_DATA_PATH)
    try:
        # Single-band contest preselects its band but still offers ALL.
        dialog.contest.setCurrentIndex(dialog.contest.findData("arrl_10m"))
        assert _items(dialog.band) == ["ALL", "10m"]
        assert dialog.band.currentText() == "10m"
        assert _items(dialog.mode) == ["MIXED", "CW", "PHONE"]
        assert dialog.mode.currentText() == "MIXED"

        dialog.contest.setCurrentIndex(dialog.contest.findData("cq_ww_cw"))
        assert _items(dialog.band) == [
            "ALL",
            "160m",
            "80m",
            "40m",
            "20m",
            "15m",
            "10m",
        ]
        assert _items(dialog.mode) == ["CW"]
        assert dialog.mode.currentText() == "CW"

        dialog.contest.setCurrentIndex(dialog.contest.findData("cq_ww_vhf"))
        assert _items(dialog.band) == ["ALL", "6m", "2m"]
        assert _items(dialog.mode) == ["MIXED", "CW", "PHONE"]
    finally:
        dialog.close()


def test_edit_selection_falls_back_without_legacy_aliases(app):
    dialog = NewContest(fsutils.APP_DATA_PATH)
    holder = SimpleNamespace(contest_dialog=dialog)
    try:
        dialog.band.clear()
        dialog.band.addItems(["ALL", "10m"])
        dialog.band.setCurrentIndex(1)
        MainWindow.refill_dropdown(holder, dialog.band, "20M", fallback="ALL")
        assert dialog.band.currentText() == "ALL"

        dialog.mode.clear()
        dialog.mode.addItems(["MIXED", "CW", "PHONE"])
        dialog.mode.setCurrentIndex(1)
        MainWindow.refill_dropdown(holder, dialog.mode, "SSB", fallback="MIXED")
        assert dialog.mode.currentText() == "MIXED"

        dialog.mode.clear()
        dialog.mode.addItem("CW")
        MainWindow.refill_dropdown(holder, dialog.mode, "SSB", fallback="MIXED")
        assert dialog.mode.currentText() == "CW"
    finally:
        dialog.close()
