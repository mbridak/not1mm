"""Generated band/mode switch panel for a log entry."""

from __future__ import annotations

from PyQt6 import QtCore, QtWidgets
from PyQt6.QtCore import pyqtSignal

from not1mm.lib import catppuccin
from not1mm.lib.band_modes import BandModeColumn

_BUTTON_PADDING = "padding: 0px 2px;"
_BUTTON_ACTIVE_STYLE = (
    f"{_BUTTON_PADDING} background-color: {catppuccin.GREEN}; "
    f"color: {catppuccin.BASE};"
)


class BandModeSelector(QtWidgets.QWidget):
    """Build a compact band/mode switch panel from BandModeColumn options."""

    band_mode_selected = pyqtSignal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._options: tuple[BandModeColumn, ...] = ()
        self._signature: tuple | None = None
        self._layout = QtWidgets.QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(4)
        self._frames: dict[str, QtWidgets.QFrame] = {}
        self._headings: dict[str, QtWidgets.QLabel] = {}
        self._buttons: dict[tuple[str, str], QtWidgets.QPushButton] = {}
        self._active_key: tuple[str, str] | None = None
        self._current_mode = ""
        self.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)

    @property
    def options(self) -> tuple[BandModeColumn, ...]:
        return self._options

    @property
    def buttons(self) -> dict[tuple[str, str], QtWidgets.QPushButton]:
        return dict(self._buttons)

    def button_for(self, mode: str, band: str):
        """Return the button for *mode* and *band*, or None."""
        return self._buttons.get((mode, band))

    def columns(self) -> tuple[str, ...]:
        return tuple(column.mode for column in self._options)

    @staticmethod
    def _normalize_options(columns) -> tuple[BandModeColumn, ...]:
        normalized = []
        for column in columns:
            if isinstance(column, BandModeColumn):
                mode, bands = column
            else:
                mode, bands = column
            normalized.append(BandModeColumn(str(mode), tuple(str(b) for b in bands)))
        return tuple(normalized)

    def set_options(self, columns) -> None:
        """Show the supplied columns, rebuilding only when their shape changes."""
        options = self._normalize_options(columns)
        signature = tuple((column.mode, tuple(column.bands)) for column in options)
        if signature == self._signature:
            return
        self._options = options
        self._signature = signature
        self._rebuild()
        if self._active_key not in self._buttons:
            self._active_key = None
        self._update_checked()

    def _clear(self) -> None:
        for frame in self._frames.values():
            self._layout.removeWidget(frame)
            frame.deleteLater()
        self._frames.clear()
        self._headings.clear()
        self._buttons.clear()

    def _rebuild(self) -> None:
        self._clear()
        for column in self._options:
            frame = QtWidgets.QFrame(self)
            frame.setObjectName(f"modeColumn{column.mode}")
            frame.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
            column_layout = QtWidgets.QVBoxLayout(frame)
            column_layout.setContentsMargins(0, 0, 0, 0)
            column_layout.setSpacing(0)
            heading = QtWidgets.QLabel(column.mode, frame)
            heading.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
            column_layout.addWidget(heading)
            for band in column.bands:
                button = QtWidgets.QPushButton(band, frame)
                button.setFlat(True)
                button.setCheckable(True)
                button.setFocusPolicy(QtCore.Qt.FocusPolicy.NoFocus)
                # QPushButton's native style minimum width is much wider than
                # these short band labels; let Qt compute the text size with
                # compact horizontal padding instead.
                button.setStyleSheet(_BUTTON_PADDING)
                button.clicked.connect(
                    lambda _checked=False, mode=column.mode, band_name=band: (
                        self._button_clicked(mode, band_name)
                    )
                )
                column_layout.addWidget(button)
                self._buttons[(column.mode, band)] = button
            column_layout.addStretch(1)
            self._layout.addWidget(frame)
            self._frames[column.mode] = frame
            self._headings[column.mode] = heading

    def _button_clicked(self, mode: str, band: str) -> None:
        self.set_active_band(band, mode)
        self.band_mode_selected.emit(band, mode)

    def set_current_mode(self, mode: str) -> None:
        """Remember the current mode for later active-band calls."""
        self._current_mode = str(mode or "")

    def set_active_band(self, band: str, mode: str | None = None) -> None:
        """Check the button for *band* in *mode* and uncheck the others."""
        mode = self._current_mode if mode is None else str(mode)
        key = (mode, band)
        self._active_key = key if key in self._buttons else None
        self._update_checked()

    def clear_active_band(self) -> None:
        self._active_key = None
        self._update_checked()

    def _update_checked(self) -> None:
        for key, button in self._buttons.items():
            active = key == self._active_key
            button.setChecked(active)
            button.setStyleSheet(_BUTTON_ACTIVE_STYLE if active else _BUTTON_PADDING)
