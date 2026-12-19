"""New Contest Dialog"""

from decimal import Decimal

from PyQt6 import QtWidgets
from PyQt6.QtCore import Qt

from not1mm.lib.contest import contest_metadata, contest_picker_entries
from not1mm.lib.ham_utility import BANDS, khz2banddef, parse_band
from not1mm.lib.i18n import load_ui

DEFAULT_SHORTWAVE_BANDS = ("160m", "80m", "40m", "20m", "15m", "10m")
MODE_CATEGORY_CHOICES = ("MIXED", "CW", "PHONE", "RTTY", "DIGITAL")
CONTEST_MODE_CATEGORIES = {
    "CW": ("CW",),
    "SSB": ("PHONE",),
    "BOTH": ("MIXED", "CW", "PHONE"),
    "RTTY": ("RTTY",),
    "DIGITAL": ("DIGITAL",),
}


def _band_name_for_mhz(value) -> str | None:
    """Canonical ham_utility band name for a declared band value."""
    try:
        if isinstance(value, str) and not value.strip().replace(".", "", 1).isdigit():
            mhz = parse_band(value)
        else:
            mhz = float(value)
    except (TypeError, ValueError):
        return None
    if not mhz:
        return None
    band = khz2banddef(Decimal(str(mhz)) * 1000)
    if band is not None and band.band_mhz:
        return band.name
    for candidate in BANDS:
        if candidate.band_mhz == mhz:
            return candidate.name
    return f"{mhz:g}m"


def band_options_for_contest(contest_class) -> list[str]:
    """The band categories compatible with a contest."""
    declared = tuple(getattr(contest_class, "Bands", ()) or ())
    if not declared:
        declared = DEFAULT_SHORTWAVE_BANDS
    options = ["ALL"]
    for value in declared:
        name = _band_name_for_mhz(value)
        if name and name not in options:
            options.append(name)
    return options


def mode_options_for_contest(contest_class) -> list[str]:
    """The Cabrillo mode categories compatible with a contest."""
    mode = str(getattr(contest_class, "Mode", "") or "").strip().upper()
    return list(CONTEST_MODE_CATEGORIES.get(mode, MODE_CATEGORY_CHOICES))


def fill_picker(combo) -> None:
    """Fill *combo* with the contests this installation can open.

    Kept a plain function so it can be exercised without a display: a combo
    only has to provide ``clear()`` and ``addItem()``.  The label is what the
    operator reads, the item data is the basename the database stores.
    """
    combo.clear()
    for label, basename in contest_picker_entries():
        combo.addItem(label, basename)


class NewContest(QtWidgets.QDialog):
    """New Contest"""

    def __init__(self, app_data_path, parent=None):
        super().__init__(parent)
        load_ui(self, app_data_path / "new_contest.ui")
        self.setModal(True)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        # The .ui file no longer lists the contests: discovery fills them in,
        # so a new plugin shows up without anybody editing the dialog.
        fill_picker(self.contest)
        self.buttonBox.clicked.connect(self.store)
        self.contest.currentTextChanged.connect(self.add_exchange_hint)
        self.contest.currentTextChanged.connect(self.update_contest_choices)
        self.update_contest_choices()

    @staticmethod
    def _replace_combo_items(combo, items) -> None:
        current = combo.currentText()
        combo.clear()
        for item in items:
            combo.addItem(item)
        if current in items:
            combo.setCurrentIndex(items.index(current))

    def update_contest_choices(self, *_args) -> None:
        """Filter band and mode choices to the selected contest."""
        metadata = contest_metadata(self.contest.currentData())
        band_options = band_options_for_contest(metadata)
        self._replace_combo_items(self.band, band_options)
        if len(band_options) == 2:
            self.band.setCurrentIndex(1)
        self._replace_combo_items(self.mode, mode_options_for_contest(metadata))

    def store(self):
        """dialog magic"""

    def add_exchange_hint(self):
        """add hint"""
        self.soapbox.setPlaceholderText("")
        self.exchange.setPlaceholderText("")
        metadata = contest_metadata(self.contest.currentData())
        self.exchange.setPlaceholderText(getattr(metadata, "EXCHANGE_HINT", "") or "")
        self.soapbox.setPlaceholderText(getattr(metadata, "SOAPBOX_HINT", "") or "")
