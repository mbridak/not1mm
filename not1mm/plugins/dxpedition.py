"""DX-Pedition plugin

A general-logging mode rather than a contest: the exchange is the two reports,
there is no scoring and no dupe checking, so the same station may be worked on
the same band as often as the operator likes (``DupeType = 4``).

The Cabrillo export is deliberately empty -- the mode has no sponsor log
format -- so :meth:`Contest.cabrillo` stays a no-op.

Only the parts that differ from :mod:`not1mm.lib.contest` are here.
"""

from not1mm.lib.contest import ContestBase
from not1mm.lib.ham_utility import get_logged_band


class Contest(ContestBase):
    """DX-Pedition: RST sent, RST received, nothing else."""

    DisplayName = "DX-Pedition"
    CabrilloName = "DX-Pedition"
    SortOrder = 60  # a mode, not a contest: keep it at the top of the picker
    Mode = "BOTH"
    DupeType = 4  # no dupe checking
    SupportsFT8 = True
    # Only the two report fields are used.
    EntryWindowInfo = ("SNTText", 450, "RCVText", 450)
    FrameText = ("SNT", "RCV")
    AccessibleNames = ("RST Sent", "RST Received")
    LogInfo = [
        "YYYY-MM-DD HH:MM:SS",
        "Call",
        "Freq",
        "Mode",
        "Snt",
        "Rcv",
    ]
    # A callsign lookup leaves the focus on the received report, not on an
    # exchange field.

    def init_contest(self, entry):
        """Start in run mode, with no call remembered yet."""
        entry.set_running(True)
        self.prev_call = ""
        super().init_contest(entry)

    def reset_label(self, entry):
        """Forget the remembered call when the callsign field is cleared."""
        self.prev_call = ""

    def cabrillo(self, filename, file_encoding):
        """No Cabrillo export: the mode has no sponsor log format."""

    def process_esm(self, entry, new_focused_widget=None, with_enter=False):
        """ESM state machine.

        A general-logging contact is over as soon as the call has been copied
        once: the first Enter after a call sends HISCALL and the exchange, the
        next sends QRZ and logs.  Nothing runs in search-and-pounce, which is
        why this is not the base's machine.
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
                elif len(entry.callsign.text()) > 2:
                    if self.prev_call == "":
                        entry.make_button_green(entry.esm_dict["HISCALL"])
                        entry.make_button_green(entry.esm_dict["EXCH"])
                        buttons_to_send.append(entry.esm_dict["HISCALL"])
                        buttons_to_send.append(entry.esm_dict["EXCH"])
                    elif self.prev_call != entry.callsign.text():
                        entry.make_button_green(entry.esm_dict["HISCALL"])
                        entry.make_button_green(entry.esm_dict["QRZ"])
                        buttons_to_send.append(entry.esm_dict["HISCALL"])
                        buttons_to_send.append(entry.esm_dict["QRZ"])
                        buttons_to_send.append("LOGIT")
                    elif self.prev_call == entry.callsign.text():
                        entry.make_button_green(entry.esm_dict["QRZ"])
                        buttons_to_send.append(entry.esm_dict["QRZ"])
                        buttons_to_send.append("LOGIT")

                    if with_enter is True:
                        if self.prev_call == "":
                            self.prev_call = entry.callsign.text()
                            entry.restore_button_color(entry.esm_dict["HISCALL"])
                            entry.restore_button_color(entry.esm_dict["EXCH"])
                            entry.make_button_green(entry.esm_dict["QRZ"])

            elif focused in (entry.fields.SNTText, entry.fields.RCVText):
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
