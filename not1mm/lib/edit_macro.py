"""Read, edit and save the function-key macro files."""

import logging
import os
from pathlib import Path
from shutil import copyfile

from PyQt6 import QtCore, QtWidgets

from not1mm import fsutils
from not1mm.lib.i18n import load_ui

logger = logging.getLogger(__name__)


class EditMacro(QtWidgets.QDialog):
    """Edit one function key's label and macro text."""

    def __init__(self, function_key, app_data_path, parent=None):
        super().__init__(parent)
        self.function_key = function_key
        load_ui(self, app_data_path / "editmacro.ui")
        self.macro_label.setText(function_key.text())
        self.the_macro.setText(function_key.toolTip())
        self._focus_macro_at_end()
        self.old_macro = function_key.toolTip()
        self.old_label = function_key.text()

    def _focus_macro_at_end(self) -> None:
        self.the_macro.setFocus()
        self.the_macro.setCursorPosition(len(self.the_macro.text()))
        self.the_macro.deselect()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QtCore.QTimer.singleShot(0, self._focus_macro_at_end)


class Macros:
    """The current contest/mode macro files and the edit dialog."""

    def __init__(self, main_window):
        self.main_window = main_window
        self.dialog = None
        self._macro_entry = None

    def _entries(self) -> list:
        """Return the log entries whose function keys show the macros."""
        main = self.main_window
        entries = getattr(main, "log_entries", None)
        if entries is not None:
            return list(entries)
        entry = getattr(main, "log_entry", None)
        if entry is not None:
            return [entry]
        # Compatibility for tests and callers that still stand in for the
        # main window directly.
        return [main]

    @staticmethod
    def _run_state(entry) -> bool:
        state = getattr(entry, "run_state", None)
        if isinstance(state, bool):
            return state
        pref = getattr(entry, "pref", None)
        if isinstance(pref, dict):
            return bool(pref.get("run_state"))
        return False

    def filename(self, write: bool = False) -> Path | str:
        """The macro file to read, or the contest copy to write.

        Reading takes the first that exists: the contest's own copy, the
        user-level copy, then the packaged default.  Writing creates the
        contest directory and the copies first, and returns the contest copy.
        Returns "" before a contest is loaded (poll_radio can ask that early).
        """
        main = self.main_window
        if main.radio_state.get("mode") in ("CW", "CW-U", "CW-L", "CW-R", "CWR"):
            macro_file = "cwmacros.txt"
        elif main.radio_state.get("mode") in (
            "RTTY",
            "RTTY-R",
            "LSB-D",
            "USB-D",
            "AM-D",
            "FM-D",
            "DIGI-U",
            "DIGI-L",
            "RTTYR",
            "PKTLSB",
            "PKTUSB",
            "FSK",
        ):
            macro_file = "rttymacros.txt"
        else:
            macro_file = "ssbmacros.txt"

        basename = getattr(main.contest, "BaseName", None)
        if not basename:
            return ""

        contest_file = fsutils.USER_DATA_PATH / basename / macro_file
        user_file = fsutils.USER_DATA_PATH / macro_file
        app_file = fsutils.APP_DATA_PATH / macro_file

        if not write:
            if contest_file.exists():
                return contest_file
            if user_file.exists():
                return user_file
            return app_file

        contest_dir = contest_file.parent
        if not contest_dir.exists():
            os.mkdir(contest_dir)

        if not user_file.exists():
            try:
                copyfile(app_file, user_file)
            except OSError as err:
                logger.critical("Error %s copying macro file.", err)
                main.show_message_box(
                    f"Error {err} copying macro file.", blocking=False
                )

        if not contest_file.exists():
            try:
                copyfile(user_file, contest_file)
            except OSError as err:
                logger.critical("Error %s copying macro file.", err)
                main.show_message_box(
                    f"Error {err} copying macro file.", blocking=False
                )

        return contest_file

    def read(self) -> None:
        """Load the current run/S&P macros onto every entry's function keys."""
        macro_file = self.filename(write=False)
        if not macro_file:
            return
        entries = self._entries()
        try:
            with open(macro_file, "r", encoding="utf-8") as file_descriptor:
                for line in file_descriptor:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    mode, fkey, buttonname, cwtext = [
                        x.strip() for x in line.split("|")
                    ]
                    if mode.upper() not in ("R", "S"):
                        continue
                    for entry in entries:
                        if (mode.upper() == "R") != self._run_state(entry):
                            continue
                        fkeys = getattr(entry, "fkey_widgets", None) or {}
                        widget = fkeys.get(fkey)
                        if widget is not None:
                            widget.setText(f"{fkey}: {buttonname}")
                            widget.setToolTip(cwtext)
        except (OSError, ValueError) as err:
            logger.info("read_cw_macros: %s", err)

    def edit_macro_file(self) -> None:
        """Open the macro file in the operating system's editor."""
        main = self.main_window
        macro_file = self.filename(write=True)
        if not macro_file:
            return

        try:
            fsutils.openFileWithOS(macro_file)
        except (FileNotFoundError, PermissionError, OSError) as err:
            logger.critical("Could not open file %s %s", macro_file, err)
            main.show_message_box(
                f"Could not open file {macro_file} {err}", blocking=False
            )
        self.read()  # TODO: this runs immediately without waiting for the editor

    def edit(self, entry_or_key, function_key=None) -> None:
        """Open the edit dialog for a function key, optionally for *entry*."""
        if function_key is None:
            entry = None
            function_key = entry_or_key
        else:
            entry = entry_or_key
        self._macro_entry = entry
        self.dialog = EditMacro(function_key, fsutils.APP_DATA_PATH, self.main_window)
        if self.main_window.current_palette:
            self.dialog.setPalette(self.main_window.current_palette)
        self.dialog.accepted.connect(self._save)
        self.dialog.exec()

    def _save(self) -> None:
        """Write the dialog's macro back to the current macro file."""
        dialog = self.dialog
        dialog.function_key.setText(dialog.macro_label.text())
        dialog.function_key.setToolTip(dialog.the_macro.text())
        dialog.close()

        entry = self._macro_entry
        if entry is None:
            entry = self.main_window
        rm = "R" if self._run_state(entry) else "S"

        _, _, new_label = dialog.macro_label.text().partition(":")
        fkey, _, old_label = dialog.old_label.partition(":")

        new_label = new_label.strip()
        old_label = old_label.strip()

        old_string = dialog.old_macro
        new_string = dialog.the_macro.text()

        macro_file = str(self.filename(write=True))

        try:
            with open(macro_file, "r") as file:
                content = file.read()
            new_content = content.replace(
                f"{rm}|{fkey}|{old_label}|{old_string}",
                f"{rm}|{fkey}|{new_label}|{new_string}",
            )
            with open(macro_file, "w") as file:
                file.write(new_content)
        except OSError as e:
            logger.error("Failed to update macro file: %s. Error: %s", macro_file, e)
        self.read()
