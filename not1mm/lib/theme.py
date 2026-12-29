"""
Theme helpers for not1mm.

Applies the Catppuccin palettes/stylesheets to the main window and provides
the semantic spot colors and status labels shared by the bandmap and the
cluster window.
"""

import logging
from dataclasses import dataclass

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QGuiApplication

from not1mm.lib import catppuccin

logger = logging.getLogger(__name__)

COMPACT_TABLE_STYLE = (
    "QTableView::item { padding: 1px; }"
    "QHeaderView::section:vertical { padding: 0px; border: none; }"
)


@dataclass(frozen=True)
class SpotColors:
    """The colors a spot is painted in."""

    text: QColor
    worked: QColor
    marked: QColor
    mult1: QColor
    mult2: QColor
    mult3: QColor
    alert: QColor


def get_spot_colors(dark: bool) -> SpotColors:
    """Return the semantic spot colors for Mocha (dark) or Latte (light)."""
    if dark:
        return SpotColors(
            text=QColor(catppuccin.TEXT),
            worked=QColor(catppuccin.L_OVERLAY0),
            marked=QColor(catppuccin.L_YELLOW),
            mult1=QColor(catppuccin.L_GREEN),
            mult2=QColor(catppuccin.L_PEACH),
            mult3=QColor(catppuccin.L_PINK),
            alert=QColor(catppuccin.RED),
        )
    return SpotColors(
        text=QColor(catppuccin.L_TEXT),
        worked=QColor(catppuccin.L_OVERLAY0),
        marked=QColor(catppuccin.L_YELLOW),
        mult1=QColor(catppuccin.L_GREEN),
        mult2=QColor(catppuccin.L_PEACH),
        mult3=QColor(catppuccin.L_PINK),
        alert=QColor(catppuccin.L_RED),
    )


def spot_status(spot, colors: SpotColors, info=None) -> tuple[str, QColor, int]:
    """Paint the spot in priority order: invalid, dupe, new mult, blank.
    spot is a Spots row; info is a ContactInfo object when available.
    Returns the reason (why is this invalid), a color, and a level for filtering.
    """
    if info and info.is_myself:
        return info.reason, colors.alert, 4
    elif spot.get("IsMarked"):
        return "Marked", colors.marked, 4
    elif spot.get("IsInvalid"):
        return info.reason if info and info.reason else "Invalid", colors.worked, 0
    elif spot.get("IsDupe"):
        return "Dupe", colors.worked, 1
    else:
        new_mults = [
            spot.get(f"Multiplier{n}")
            for n in (1, 2, 3)
            if spot.get(f"IsMultiplier{n}") and spot.get(f"Multiplier{n}")
        ]
        if new_mults:
            mult_str = ", ".join(new_mults)
            if len(new_mults) >= 3:
                prefix, pen_color = "Triple Mult", colors.mult3
            elif len(new_mults) == 2:
                prefix, pen_color = "Double Mult", colors.mult2
            else:
                prefix, pen_color = "New Mult", colors.mult1
            return f"{prefix}: {mult_str}", pen_color, 3
    return "", colors.text, 2


def is_it_dark() -> bool:
    """Return True when the desktop color scheme is dark."""
    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


def table_palette_colors() -> tuple[QColor, QColor, QColor]:
    """Header, normal cell, and total-cell backgrounds for dock tables."""
    if is_it_dark():
        return (
            QColor(catppuccin.SURFACE0),
            QColor(catppuccin.MANTLE),
            QColor(catppuccin.CRUST),
        )
    return (
        QColor(catppuccin.L_SURFACE0),
        QColor(catppuccin.L_MANTLE),
        QColor(catppuccin.L_CRUST),
    )


def setDarkMode(self, setdarkmode=False) -> None:
    """Apply Catppuccin Mocha (dark) or system palette (light)."""

    logger.debug("Dark mode set to: %s", setdarkmode)

    self.spot_colors = get_spot_colors(setdarkmode)
    cmd = {"cmd": "DARKMODE", "state": setdarkmode}
    if self.bandmap_window:
        self.bandmap_window.msg_from_main(cmd)
    if self.cluster_window:
        self.cluster_window.msg_from_main(cmd)
    if self.spotlist_window:
        self.spotlist_window.msg_from_main(cmd)
    for name in (
        "dxcc_window",
        "zone_window",
        "multiplier_window",
        "statistics_window",
    ):
        window = getattr(self, name, None)
        if window is not None:
            window.msg_from_main(cmd)

    if setdarkmode:
        self.current_palette = catppuccin.build_palette()
        stylesheet = catppuccin.STYLESHEET
        self.text_color = QColor(catppuccin.TEXT)
    else:
        self.current_palette = catppuccin.build_latte_palette()
        stylesheet = catppuccin.LATTE_STYLESHEET
        self.text_color = QColor(catppuccin.L_TEXT)

    self.setPalette(self.current_palette)
    self.setStyleSheet(stylesheet)
    self.menuFile.setPalette(self.current_palette)
    self.menuHelp.setPalette(self.current_palette)
    self.menuOther.setPalette(self.current_palette)
    self.menuView.setPalette(self.current_palette)
    self.menuWindow.setPalette(self.current_palette)
    self.log_entry.fields.apply_palette(self.current_palette)
    self.log_entry.cw_entry.setPalette(self.current_palette)

    edit_dialog = getattr(self.log_window, "edit_contact_dialog", None)
    if edit_dialog is not None:
        edit_dialog.setPalette(self.current_palette)
        edit_dialog.apply_theme()
