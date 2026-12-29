"""Generated BandModeSelector widget tests (Step 4.1 standalone)."""

from types import SimpleNamespace

import pytest
from PyQt6 import QtCore, QtWidgets

from not1mm.lib import catppuccin
from not1mm.lib.band_mode_selector import BandModeSelector
from not1mm.lib.band_modes import BandModeColumn, build_band_mode_columns


@pytest.fixture(scope="module")
def app():
    instance = QtWidgets.QApplication.instance()
    return instance or QtWidgets.QApplication([])


def _options():
    return (
        BandModeColumn("CW", ("40m", "20m")),
        BandModeColumn("SSB", ("40m", "20m")),
    )


def test_selector_builds_columns_and_buttons(app):
    selector = BandModeSelector()
    selector.set_options(_options())

    assert selector.columns() == ("CW", "SSB")
    assert list(selector.buttons) == [
        ("CW", "40m"),
        ("CW", "20m"),
        ("SSB", "40m"),
        ("SSB", "20m"),
    ]
    assert selector.button_for("CW", "40m").text() == "40m"
    assert selector.button_for("SSB", "20m").text() == "20m"
    assert selector.button_for("FM", "20m") is None
    assert selector.findChild(QtWidgets.QFrame, "modeColumnCW") is not None
    assert selector.findChild(QtWidgets.QFrame, "modeColumnFM") is None
    selector.deleteLater()


def test_clicking_button_updates_highlight_and_emits(app):
    selector = BandModeSelector()
    selector.set_options(_options())
    emitted = []
    selector.band_mode_selected.connect(lambda band, mode: emitted.append((band, mode)))

    selector.button_for("SSB", "20m").click()

    assert emitted == [("20m", "SSB")]
    assert selector.button_for("SSB", "20m").isChecked() is True
    assert selector.button_for("CW", "20m").isChecked() is False
    active_style = selector.button_for("SSB", "20m").styleSheet()
    assert f"background-color: {catppuccin.GREEN};" in active_style
    assert f"color: {catppuccin.BASE};" in active_style
    assert "background-color" not in selector.button_for("CW", "20m").styleSheet()
    selector.deleteLater()


def test_active_band_highlight_and_clear(app):
    selector = BandModeSelector()
    selector.set_options(_options())

    selector.set_current_mode("CW")
    selector.set_active_band("20m")
    assert selector.button_for("CW", "20m").isChecked() is True
    assert selector.button_for("CW", "40m").isChecked() is False

    selector.set_active_band("40m", "SSB")
    assert selector.button_for("CW", "20m").isChecked() is False
    assert selector.button_for("SSB", "40m").isChecked() is True

    selector.set_current_mode("SSB")
    selector.clear_active_band()
    assert not any(button.isChecked() for button in selector.buttons.values())
    assert not any(
        "background-color" in button.styleSheet()
        for button in selector.buttons.values()
    )

    selector.set_active_band("missing", "CW")
    assert not any(button.isChecked() for button in selector.buttons.values())
    selector.deleteLater()


def test_unchanged_options_do_not_destroy_buttons(app):
    selector = BandModeSelector()
    selector.set_options(_options())
    button = selector.button_for("CW", "20m")
    selector.set_active_band("20m", "CW")

    selector.set_options(_options())

    assert selector.button_for("CW", "20m") is button
    assert button.isChecked() is True
    selector.deleteLater()


def test_changed_options_rebuild_and_preserve_highlight(app):
    selector = BandModeSelector()
    selector.set_options(_options())
    old_button = selector.button_for("CW", "20m")
    selector.set_active_band("20m", "CW")

    selector.set_options(
        (
            BandModeColumn("CW", ("20m", "15m")),
            BandModeColumn("SSB", ("20m",)),
            BandModeColumn("FM", ("20m",)),
        )
    )

    assert selector.button_for("CW", "20m") is not old_button
    assert selector.button_for("CW", "40m") is None
    assert selector.button_for("CW", "15m") is not None
    assert selector.button_for("FM", "20m") is not None
    assert selector.button_for("CW", "20m").isChecked() is True
    assert selector.columns() == ("CW", "SSB", "FM")

    selector.set_options((BandModeColumn("RTTY", ("20m",)),))
    assert selector.button_for("CW", "20m") is None
    assert selector.button_for("RTTY", "20m").isChecked() is False
    selector.deleteLater()


def test_selector_builds_from_band_mode_columns_for_contests(app):
    hf = SimpleNamespace(Mode="BOTH", Bands=(1.8, 3.5, 7, 14, 21, 28))
    single = SimpleNamespace(Mode="BOTH", Bands=(28,))
    vhf = SimpleNamespace(Mode="BOTH", Bands=(50, 144, 432))
    general = SimpleNamespace(Mode="BOTH", Bands=())

    for contest, pref in (
        (hf, {"bands": ["20m", "40m"]}),
        (single, {}),
        (vhf, {}),
        (general, {"bands": ["20m", "15m"]}),
    ):
        columns = build_band_mode_columns(
            contest,
            {"ModeCategory": "SSB+CW"},
            pref,
            current_mode="FM",
        )
        selector = BandModeSelector()
        selector.set_options(columns)
        assert selector.columns() == tuple(column.mode for column in columns)
        assert len(selector.buttons) == sum(len(column.bands) for column in columns)
        selector.deleteLater()


def test_generated_controls_do_not_enter_tab_cycle(app):
    selector = BandModeSelector()
    selector.set_options(_options())
    assert selector.focusPolicy() == QtCore.Qt.FocusPolicy.NoFocus
    for button in selector.buttons.values():
        assert button.focusPolicy() == QtCore.Qt.FocusPolicy.NoFocus
    selector.deleteLater()
