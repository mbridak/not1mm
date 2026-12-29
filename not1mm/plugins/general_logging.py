"""General Logging plugin

A general-logging mode rather than a contest: the exchange is the two reports
plus a name and a free-text comment, there is no scoring and no dupe checking
(``DupeType = 4``).

The Cabrillo export is deliberately empty -- the mode has no sponsor log
format -- so :meth:`Contest.cabrillo` stays a no-op.

Only the parts that differ from :mod:`not1mm.lib.contest` are here.
"""

from not1mm.lib.contest import ContestBase
from not1mm.lib.ham_utility import get_logged_band


class Contest(ContestBase):
    """General Logging: reports, name and comment."""

    DisplayName = "General Logging"
    CabrilloName = "General-Logging"
    SortOrder = 50  # a mode, not a contest: keep it at the top of the picker
    Mode = "BOTH"
    DupeType = 4  # no dupe checking
    SupportsFT8 = True
    EntryWindowInfo = (
        "SNTText",
        450,
        "RCVText",
        450,
        "NameText",
        855,
        "CommentText",
        1695,
    )
    FrameText = ("SNT", "RCV", "Name", "Comment")
    AccessibleNames = ("RST Sent", "RST Received", "Name", "Comment")
    # A callsign lookup leaves the focus on the name field.
    # The name and the comment contain spaces, so a space is text and not a
    # separator in either extra field.
    SpaceKeepsFocus = ("NameText", "CommentText")
    LogInfo = [
        "YYYY-MM-DD HH:MM:SS",
        "Call",
        "Freq",
        "Mode",
        "Snt",
        "Rcv",
        "Name",
        "Comment",
    ]

    def interface(self, entry):
        """Label the fields."""
        super().interface(entry)

    def cabrillo(self, filename, file_encoding):
        """No Cabrillo export: the mode has no sponsor log format."""

    def process_esm(self, entry, new_focused_widget=None, with_enter=False):
        """ESM state machine.

        The contact is finished as soon as one of the exchange fields has been
        typed in; there is nothing to ask the other station to repeat, so this
        does not use the base's empty-field test.
        """
        parent = self.parent
        if new_focused_widget is not None:
            entry.current_widget_object = new_focused_widget
        focused = getattr(entry, "current_widget_object", None)

        for a_button in entry.fkey_widgets.values():
            entry.restore_button_color(a_button)

        buttons_to_send = []

        if parent.pref.get("run_state"):
            if focused is entry.callsign:
                if len(entry.callsign.text()) < 3:
                    entry.make_button_green(entry.esm_dict["CQ"])
                    buttons_to_send.append(entry.esm_dict["CQ"])
                    entry.esm_call_sent = ""
                elif len(entry.callsign.text()) > 2:
                    entry.make_button_green(entry.esm_dict["HISCALL"])
                    entry.make_button_green(entry.esm_dict["EXCH"])
                    buttons_to_send.append(entry.esm_dict["HISCALL"])
                    buttons_to_send.append(entry.esm_dict["EXCH"])

            elif focused in (entry.fields.NameText, entry.fields.CommentText):
                # If the operator corrected a busted callsign after the
                # exchange was already sent, resend the corrected call ahead of
                # the QRZ/TU macro so the other station logs the right
                # callsign before the QSO is wiped.
                self._resend_corrected_call(entry, buttons_to_send)
                entry.make_button_green(entry.esm_dict["QRZ"])
                buttons_to_send.append(entry.esm_dict["QRZ"])
                buttons_to_send.append("LOGIT")

            if with_enter is True and bool(len(buttons_to_send)):
                for button in buttons_to_send:
                    if button:
                        if button == "LOGIT":
                            entry.save_contact()
                            entry.esm_call_sent = ""
                            continue
                        if button == entry.esm_dict.get("HISCALL"):
                            entry.esm_call_sent = entry.callsign.text()
                        entry.process_function_key(button)
        else:
            if focused is entry.callsign:
                if len(entry.callsign.text()) > 2:
                    entry.make_button_green(entry.esm_dict["MYCALL"])
                    buttons_to_send.append(entry.esm_dict["MYCALL"])

            elif focused in (entry.fields.NameText, entry.fields.CommentText):
                entry.make_button_green(entry.esm_dict["QRZ"])
                buttons_to_send.append(entry.esm_dict["QRZ"])
                buttons_to_send.append("LOGIT")

            if with_enter is True and bool(len(buttons_to_send)):
                for button in buttons_to_send:
                    if button:
                        if button == "LOGIT":
                            entry.save_contact()
                            continue
                        entry.process_function_key(button)

    def ft8_handler(self, entry, packet):
        """Log a QSO reported by WSJT-X or fldigi over UDP."""
        entry.callsign.setText(packet.get("CALL"))
        entry.contact["Call"] = packet.get("CALL", "")
        entry.contact["SNT"] = packet.get("RST_SENT", "59")
        entry.contact["RCV"] = packet.get("RST_RCVD", "59")
        their_grid = packet.get("GRIDSQUARE", "")
        if their_grid:
            entry.contact["GridSquare"] = their_grid
        if packet.get("SUBMODE"):
            entry.contact["Mode"] = packet.get("SUBMODE", "ERR")
        else:
            entry.contact["Mode"] = packet.get("MODE", "ERR")
        entry.contact["Freq"] = round(float(packet.get("FREQ", "0.0")) * 1000, 2)
        entry.contact["QSXFreq"] = round(float(packet.get("FREQ", "0.0")) * 1000, 2)
        entry.contact["Band"] = get_logged_band(
            str(int(float(packet.get("FREQ", "0.0")) * 1000000))
        )
        entry.save_contact()

    def populate_history_info_line(self, entry):
        """Show the call, name and user text for the typed callsign."""
        parent = self.parent
        result = parent.database.fetch_call_history(entry.callsign.text())
        if result:
            entry.history_info.setText(
                f"{result.get('Call', '')}, {result.get('Name', '')}, "
                f"{result.get('UserText', '...')}"
            )
        else:
            entry.history_info.setText("")

    def check_call_history(self, entry):
        """Fill the name from the call history file when it is empty."""
        parent = self.parent
        result = parent.database.fetch_call_history(entry.callsign.text())
        if result:
            entry.history_info.setText(f"{result.get('UserText', '')}")
            if entry.fields.NameText.text() == "":
                entry.fields.NameText.setText(f"{result.get('Name', '')}")
