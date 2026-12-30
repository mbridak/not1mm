"""Weekly RTTY Test (WRT)

Find rules at: https://radiosport.world/wrt.html

80m to 10m, once per band, RTTY.  The exchange is a name and a
state/province/country, and every station worked is a multiplier once for the
contest.

Only the parts that differ from :mod:`not1mm.lib.contest` are here.
"""

from not1mm.lib.contest import ContestBase
from not1mm.lib.ham_utility import get_logged_band


class Contest(ContestBase):
    """Weekly RTTY Test."""

    DisplayName = "WEEKLY RTTY TEST"
    CabrilloName = "WRT"
    Mode = "RTTY"  # CW SSB BOTH RTTY
    EXCHANGE_HINT = "Name + SPC"
    DupeType = 2  # work each band once
    SupportsFT8 = True
    SendsRTCScore = True
    PointsPerContact = 1
    Bands = (3.5, 7, 14, 21, 28)
    LogInfo = [
        "YYYY-MM-DD HH:MM:SS",
        "Call",
        "Freq",
        "Exchange1",
        "M1",
        "PTS",
    ]
    # The reports are not part of this contest's exchange.
    EntryWindowInfo = ("NameText", 855, "SectText", 600)
    FrameText = ("Name", "SPC")
    AccessibleNames = (
        "Name",
        "SPC",
    )
    # Each callsign worked, once for the whole contest.
    NumMults = 1
    Multiplier1Name = "CallSign"
    MultSqlString = "CallSign"
    IsMult1Per = 4

    def set_contact_vars(self, contact, entry):
        """The exchange, the combined key for the QSO line, and the multiplier."""
        contact["SNT"] = self.report_default()
        contact["RCV"] = self.report_default()
        contact["Name"] = entry.fields.NameText.text().upper()
        contact["Sect"] = entry.fields.SectText.text()
        contact["Exchange1"] = (
            f"{entry.fields.NameText.text().upper()} {entry.fields.SectText.text()}"
        )

    def after_recalculate_mults(self):
        """Refresh the log window, as the module's replay did."""
        cmd = {}
        cmd["cmd"] = "UPDATELOG"
        if self.parent.log_window:
            self.parent.log_window.msg_from_main(cmd)

    def process_esm(self, entry, new_focused_widget=None, with_enter=False):
        """ESM state machine.

        The exchange is a name *and* a state/province/country, so both entry
        fields have to be filled with letters before the contact is finished,
        and the macros go to fldigi as one string.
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

            elif focused in (entry.fields.SntNrText, entry.fields.Exchange1Text):
                if (
                    entry.fields.SectText.text() == ""
                    or entry.fields.NameText.text() == ""
                ):
                    entry.make_button_green(entry.esm_dict["AGN"])
                    buttons_to_send.append(entry.esm_dict["AGN"])
                elif (
                    entry.fields.NameText.text().isalpha()
                    and entry.fields.SectText.text().isalpha()
                ):
                    self._resend_corrected_call(entry, buttons_to_send)
                    entry.make_button_green(entry.esm_dict["QRZ"])
                    buttons_to_send.append(entry.esm_dict["QRZ"])
                    buttons_to_send.append("LOGIT")
                else:
                    entry.make_button_green(entry.esm_dict["AGN"])
                    buttons_to_send.append(entry.esm_dict["AGN"])

            if with_enter is True and bool(len(buttons_to_send)):
                sendstring = ""
                for button in buttons_to_send:
                    if button:
                        if button == "LOGIT":
                            entry.save_contact()
                            entry.esm_call_sent = ""
                            continue
                        if button == entry.esm_dict.get("HISCALL"):
                            entry.esm_call_sent = entry.callsign.text()
                        sendstring = (
                            f"{sendstring}{entry.process_macro(button.toolTip())} "
                        )
                parent.fldigi_util.send_string(sendstring)
        else:
            if focused is entry.callsign:
                if len(entry.callsign.text()) > 2:
                    entry.make_button_green(entry.esm_dict["MYCALL"])
                    buttons_to_send.append(entry.esm_dict["MYCALL"])

            elif focused in (entry.fields.SntNrText, entry.fields.Exchange1Text):
                if (
                    entry.fields.SectText.text() == ""
                    or entry.fields.NameText.text() == ""
                ):
                    entry.make_button_green(entry.esm_dict["AGN"])
                    buttons_to_send.append(entry.esm_dict["AGN"])
                elif (
                    entry.fields.NameText.text().isalpha()
                    and entry.fields.SectText.text().isalpha()
                ):
                    entry.make_button_green(entry.esm_dict["EXCH"])
                    buttons_to_send.append(entry.esm_dict["EXCH"])
                    buttons_to_send.append("LOGIT")
                else:
                    entry.make_button_green(entry.esm_dict["AGN"])
                    buttons_to_send.append(entry.esm_dict["AGN"])

            if with_enter is True and bool(len(buttons_to_send)):
                sendstring = ""
                for button in buttons_to_send:
                    if button:
                        if button == "LOGIT":
                            entry.save_contact()
                            continue
                        sendstring = (
                            f"{sendstring}{entry.process_macro(button.toolTip())} "
                        )
                parent.fldigi_util.send_string(sendstring)

    def ft8_handler(self, entry, the_packet: dict):
        """Process an FT8/digital QSO packet for this contest."""
        parent = self.parent
        entry.callsign.setText(the_packet.get("CALL"))
        entry.contact["Call"] = the_packet.get("CALL", "")
        entry.contact["SNT"] = self.report_default()
        entry.contact["RCV"] = self.report_default()
        entry.contact["Exchange1"] = the_packet.get("SRX_STRING", "")
        if " " in str(the_packet.get("SRX_STRING", "")):
            exch1, exch2 = str(the_packet.get("SRX_STRING", "")).strip().split(" ")
            entry.fields.NameText.setText(exch1)
            entry.fields.SectText.setText(exch2)
        entry.contact["Mode"] = the_packet.get("MODE", "ERR")
        entry.contact["Freq"] = round(float(the_packet.get("FREQ", "0.0")) * 1000, 2)
        entry.contact["QSXFreq"] = round(float(the_packet.get("FREQ", "0.0")) * 1000, 2)
        entry.contact["Band"] = get_logged_band(
            str(int(float(the_packet.get("FREQ", "0.0")) * 1000000))
        )
        result = parent.database.fetch_call_exists(the_packet.get("CALL", ""))
        entry.contact["IsMultiplier1"] = 0 if result.get("call_count", "") else 1
        entry.save_contact()

    def cabrillo_qso_line(self, contact):
        """The WRT line: the sent exchange, then the received name and SPC."""
        the_date_and_time = contact.get("TS", "")
        loggeddate = the_date_and_time[:10]
        loggedtime = the_date_and_time[11:13] + the_date_and_time[14:16]
        frequency = str(round(contact.get("Freq", "0"))).rjust(5)
        exch1 = ""
        exch2 = ""
        if " " in str(contact.get("Exchange1", "")):
            exch1, exch2 = str(contact.get("Exchange1", "")).strip().split(" ")
        return (
            f"QSO: {frequency} {self.cabrillo_mode(contact.get('Mode', ''))} "
            f"{loggeddate} {loggedtime} "
            f"{contact.get('StationPrefix', '').ljust(13)} "
            f"{str(contact.get('SentNr', '')).upper()} "
            f"{contact.get('Call', '').ljust(13)} "
            f"{exch1.ljust(10)} "
            f"{exch2.ljust(5)} "
        )

    def populate_history_info_line(self, entry):
        """Show what the call history file knows about this call."""
        result = self.parent.database.fetch_call_history(entry.callsign.text())
        if result:
            entry.history_info.setText(
                f"{result.get('Call', '')}, {result.get('Name', '')}, "
                f"{result.get('Sect', '')}, {result.get('UserText', '...')}"
            )
        else:
            entry.history_info.setText("")

    def check_call_history(self, entry):
        """Fill the exchange from the call history file when it is empty."""
        parent = self.parent
        result = parent.database.fetch_call_history(entry.callsign.text())
        if result:
            entry.history_info.setText(f"{result.get('UserText', '')}")
            if entry.fields.NameText.text() == "":
                entry.fields.NameText.setText(f"{result.get('Name', '')}")
            if entry.fields.SectText.text() == "":
                entry.fields.SectText.setText(f"{result.get('Sect', '')}")
