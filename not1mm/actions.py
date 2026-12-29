"""
Functions called from key events

Parameters: self (MainWindow), entry (LogEntry)

All UPPER CASE functions from this file (except when prefixed with _) appear in
the Action dropdown list, in the order they are defined in this file.

The function doc string is used as action description in the Edit Keys dialog.
"""

import re

from not1mm import fsutils
from not1mm.lib.edit_keys import EditKeys, hotkey_window
from not1mm.lib.edit_opon import OpOn
from not1mm.lib.preferences import Preferences

default_key_bindings = {
    "Ctrl+R": "TOGGLE_RUN",
    "Ctrl+L": "LOG_NOW",
    "Ctrl+=": "LOG_NOW",
    "Ctrl+K": "TOGGLE_CW_INPUT",
    "Ctrl+Shift+K": "TOGGLE_CW_INPUT",
    "Callsign:Up": "PREV_SPOT",
    "Callsign:Down": "NEXT_SPOT",
    "Report:Up": "RST_INCR",
    "Report:Down": "RST_DECR",
    "Exchange:Up": "EXCH_INCR",
    "Exchange:Down": "EXCH_DECR",
    "Ctrl+G": "FIND_DX",
    "Ctrl+M": "MARK_SPOT",
    "Ctrl+Return": "ADD_SPOT",
    "Ctrl+Q": "JUMP_TO_CQ",
    "Ctrl+S": "SPOT_DX",
    "Ctrl+,": "VFO_DOWN",
    "Ctrl+.": "VFO_UP",
    "PgDown": "CW_SPEED_DOWN",
    "PgUp": "CW_SPEED_UP",
    "Ctrl+J": "ROTATE",
    "Ctrl+Shift+J": "ROTATE_LP",
    "[": "ROTATE_LEFT",
    "]": "ROTATE_RIGHT",
    "Ctrl+W": "CLEAR_INPUTS",
    "Esc": "STOP_ALL",
    "Ctrl+O": "OPON",
    "Ctrl+T": "ADD_TEST_DATA",
}

# pylint: disable=invalid-name


def NO_ACTION(self, entry) -> None:  # pylint: disable=unused-argument
    """Select key combination and action to bind"""


def TOGGLE_RUN(self, entry) -> None:
    """Toggle between RUN and S&P"""
    entry.toggle_run_sp()


def LOG_NOW(self, entry) -> None:
    """Log the current contact"""
    entry.save_contact()


def TOGGLE_CW_INPUT(self, entry) -> None:
    """Toggle CW text entry field"""
    entry.toggle_cw_entry()


def PREV_SPOT(self, entry) -> None:
    """Jump to the previous spot in the bandmap. Skip the dupes."""
    cmd = {}
    cmd["cmd"] = "PREVSPOT"
    cmd["call"] = entry.callsign.text()
    if self.bandmap_window:
        self.bandmap_window.msg_from_main(cmd)


def NEXT_SPOT(self, entry) -> None:
    """Jump to the next spot in the bandmap. Skip the dupes."""
    cmd = {}
    cmd["cmd"] = "NEXTSPOT"
    cmd["call"] = entry.callsign.text()
    if self.bandmap_window:
        self.bandmap_window.msg_from_main(cmd)


def FIND_DX(self, entry) -> None:
    """Tune to a spot matching the partial callsign"""
    dx = entry.callsign.text()
    if dx:
        cmd = {}
        cmd["cmd"] = "FINDDX"
        cmd["callsign"] = dx
        if self.bandmap_window:
            self.bandmap_window.msg_from_main(cmd)


def SPOT_DX(self, entry) -> None:
    """Spot the callsign to the cluster"""
    self.spot_dx()


def ADD_SPOT(self, entry) -> None:
    """Add callsign to local bandmap"""
    self.mark_spot(comment=self.current_mode, marked=False)


def MARK_SPOT(self, entry) -> None:
    """Mark callsign to work later"""
    self.mark_spot(comment=self.current_mode, marked=True)


def JUMP_TO_CQ(self, entry) -> None:
    """Jump to the last CQ frequency"""
    if self.cq_freq:
        self.radio_state["vfoa"] = self.cq_freq
        if self.rig_control:
            self.rig_control.set_vfo(self.cq_freq)
        entry.set_running(True)
        entry.clearinputs()


def VFO_DOWN(self, entry) -> None:
    """Step the VFO frequency down"""
    freq = self.radio_state.get("vfoa")
    selected_mode = self.radio_state.get("mode")
    if selected_mode == "CW":
        deltaf = 20
    elif selected_mode in ["LSB", "USB", "SSB"]:
        deltaf = 100
    else:
        deltaf = 0
    vfo = int(freq) - deltaf
    if self.rig_control:
        self.rig_control.set_vfo(vfo)


def VFO_UP(self, entry) -> None:
    """Step the VFO frequency up"""
    freq = self.radio_state.get("vfoa")
    selected_mode = self.radio_state.get("mode")
    if selected_mode == "CW":
        deltaf = 20
    elif selected_mode in ["LSB", "USB", "SSB"]:
        deltaf = 100
    else:
        deltaf = 0
    vfo = int(freq) + deltaf
    if self.rig_control:
        self.rig_control.set_vfo(vfo)


def _select_vfo_at(self, index: int) -> None:
    radio = getattr(self, "rig_control", None)
    if radio is None:
        return
    vfos = getattr(radio, "vfos", ())
    if len(vfos) <= index:
        return
    radio.select_vfo(vfos[index])


def VFO_A(self, entry) -> None:
    """Select VFO A as the active input"""
    _select_vfo_at(self, 0)


def VFO_B(self, entry) -> None:
    """Select VFO B as the active input"""
    _select_vfo_at(self, 1)


def VFO_TOGGLE(self, entry) -> None:
    """Toggle the active input between VFO A and VFO B"""
    radio = getattr(self, "rig_control", None)
    if radio is None:
        return
    vfos = getattr(radio, "vfos", ())
    if len(vfos) < 2:
        return
    if radio.active_vfo is vfos[0]:
        radio.select_vfo(vfos[1])
    else:
        radio.select_vfo(vfos[0])


def TOGGLE_VFO_SYNC(self, entry) -> None:
    """Toggle the Synchronize VFOs mode"""
    self.actionSynchronize_VFOs.setChecked(not self.actionSynchronize_VFOs.isChecked())
    self.synchronize_vfos_triggered()


def CW_SPEED_UP(self, entry) -> None:
    """Increase CW sending speed"""
    if self.cw is not None:
        self.cw.speed += self.pref.get("cwstepping", 1)
        entry.cw_speed.setValue(self.cw.speed)
        if self.cw.servertype == 1:
            self.cw.sendcw(f"\x1b2{self.cw.speed}")
        if self.cw.servertype == 2:
            self.cw.set_winkeyer_speed(entry.cw_speed.value())


def CW_SPEED_DOWN(self, entry) -> None:
    """Decrease CW sending speed"""
    if self.cw is not None:
        self.cw.speed -= self.pref.get("cwstepping", 1)
        entry.cw_speed.setValue(self.cw.speed)
        if self.cw.servertype == 1:
            self.cw.sendcw(f"\x1b2{self.cw.speed}")
        if self.cw.servertype == 2:
            self.cw.set_winkeyer_speed(entry.cw_speed.value())


def RST_INCR(self, entry, increment=1) -> None:
    """Increment report in RST field"""
    # Use the focused report; otherwise the received one (so the action also
    # works from elsewhere).  A contest may show neither or only one.
    reports = entry.fields.report_edits()
    if not reports:
        return
    widget = next((edit for edit in reports if edit.hasFocus()), reports[-1])
    text = widget.text()
    # this assumes the "interesting" part of the report is always the 2nd digit
    if len(text) >= 2 and text[1].isnumeric():
        new_digit = int(text[1]) + increment
        if 0 <= new_digit <= 9:
            position = widget.cursorPosition()
            widget.setText(text[:1] + str(new_digit) + text[2:])
            widget.setCursorPosition(position)


def RST_DECR(self, entry) -> None:
    """Decrement report in RST field"""
    RST_INCR(self, entry, increment=-1)


def EXCH_INCR(self, entry, increment=1) -> None:
    """Increment number in exchange field"""
    # Use the focused exchange box; otherwise the last one (so the action also
    # works from elsewhere).  The boxes come from the contest's declaration.
    extras = entry.extra_edits()
    if not extras:
        return
    widget = next((edit for edit in extras if edit.hasFocus()), extras[-1])
    # find the first number in the text (groups: prefix, number, suffix)
    if m := re.match(r"(.*?)(\d+)(.*)", widget.text()):
        len_number = len(m.group(2))
        new_number = int(m.group(2)) + increment
        if new_number >= 0:  # refuse to go negative
            position = widget.cursorPosition()
            # build a string with the same length
            widget.setText(m.group(1) + str(new_number).zfill(len_number) + m.group(3))
            if (
                len(str(new_number)) > len_number
                and position >= len(m.group(1)) + len_number
            ):
                position += 1  # 9 -> 10: move cursor one to the right
            widget.setCursorPosition(position)


def EXCH_DECR(self, entry) -> None:
    """Decrement number in exchange field"""
    EXCH_INCR(self, entry, increment=-1)


def ROTATE(self, entry) -> None:
    """Rotate antenna towards current contact"""
    self.rotator_window.the_eye_of_sauron()


def ROTATE_LP(self, entry) -> None:
    """Rotate antenna to long-path bearing of contact"""
    self.rotator_window.rotate_long_path()


def ROTATE_LEFT(self, entry) -> None:
    """Rotate antenna 30° left (counter-clockwise)"""
    self.rotator_window.rotate_left()


def ROTATE_RIGHT(self, entry) -> None:
    """Rotate antenna 30° right (clockwise)"""
    self.rotator_window.rotate_right()


def CLEAR_INPUTS(self, entry) -> None:
    """Clear the input fields

    Additionally, this also clears the system message. Normal clearinputs() is
    called very often; clear the message only on user request.
    """
    entry.clearinputs()
    self.statusbar.clearMessage()


def STOP_ALL(self, entry) -> None:
    """Stop CW sending and antenna rotation"""
    self.stop_all()


def OPON(self, entry) -> None:
    """
    Ctrl+O Open the OPON dialog.
    """

    self.opon_dialog = OpOn(fsutils.APP_DATA_PATH, self)
    if self.current_palette:
        self.opon_dialog.setPalette(self.current_palette)
    self.opon_dialog.open()


def ADD_TEST_DATA(self, entry) -> None:
    """Add test data to the log"""
    if hasattr(self.contest, "add_test_data"):
        self.contest.add_test_data(self)


def EDIT_KEYS(self, entry) -> None:
    """Open the Edit Keys dialog"""

    def finished():
        self.edit_keys_dialog = None

    if self.edit_keys_dialog is None:
        key_bindings = self.pref.get("key_bindings", default_key_bindings)
        self.edit_keys_dialog = EditKeys(key_bindings=key_bindings, parent=self)
        if self.current_palette:
            self.edit_keys_dialog.setPalette(self.current_palette)
        self.edit_keys_dialog.accepted.connect(self.edit_keys_dialog.save_keys)
        self.edit_keys_dialog.finished.connect(finished)
        self.edit_keys_dialog.show()


def SHOW_HOTKEYS(self, entry) -> None:
    """Show the hotkeys help window"""
    hotkey_window(self, default_key_bindings)


def DEBUG_DUMP_SPOTS(self, entry) -> None:
    """Dump the Spots database for debugging"""
    self.spots.dump()
