"""ARRL RTTY Roundup plugin

Find rules at: http://www.arrl.org/rtty-roundup

80/40/20/15/10m, once per band.  The exchange is a state/province (or a serial
from a station outside W/VE), every contact is one point, and each state or
province and each DXCC country is a multiplier once per band.

Only the parts that differ from :mod:`not1mm.lib.contest` are here.
"""

from not1mm.lib.contest import ContestBase
from not1mm.lib.fields import DEFAULT_ENTRY_WINDOW
from not1mm.lib.ham_utility import get_logged_band


class Contest(ContestBase):
    """ARRL RTTY Roundup."""

    DisplayName = "ARRL RTTY Roundup"
    CabrilloName = "ARRL-RTTY"
    Mode = "RTTY"
    PointsPerContact = 1
    DupeType = 2  # once per band
    EXCHANGE_HINT = "State/Province or #"
    SupportsFT8 = True
    SendsRTCScore = True
    Bands = (3.5, 7, 14, 21, 28)
    EntryWindowInfo = DEFAULT_ENTRY_WINDOW
    FrameText = ("SNT", "RCV", "SentNR", "State|Prov|SN")
    AccessibleNames = ("RST Sent", "", "Sent Number", "State Province or Serial Number")
    # A state/province (or serial) and a DXCC country, each once per band.
    NumMults = 1
    Multiplier1Name = "CountryPrefix"
    MultSqlString = "CountryPrefix"
    IsMult1Per = 2

    def show_mults(self, rtc=None):
        """States/provinces once per band, plus DXCC once per band.

        A W/VE station sends its state/province (stored as text) and everyone
        else a serial (stored as an integer), so the two are told apart by
        ``typeof``.
        """
        database = self.parent.database
        contest = database.current_contest
        us_ve = database.exec_sql(
            "select count(DISTINCT(NR || ':' || Mode)) as mult_count "
            f"from dxlog where ContestNR = {contest} and typeof(NR) = 'text';"
        ).get("mult_count", 0)
        dx = database.exec_sql(
            "select count(DISTINCT(CountryPrefix || ':' || Mode)) as mult_count "
            f"from dxlog where ContestNR = {contest} and typeof(NR) = 'integer';"
        ).get("mult_count", 0)
        if rtc is not None:
            return dx, us_ve
        return us_ve + dx

    def get_mults(self):
        """The score page wants the country and the state counts separately."""
        country, state = self.show_mults(rtc=True)
        return {"country": country, "state": state}

    def recalculate_mults(self):
        """No marks: this contest never set ``IsMultiplier1`` (see §28)."""

    def process_esm(self, entry, new_focused_widget=None, with_enter=False):
        """ESM state machine, with the RTTY HISCALL not re-sending the exchange."""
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

            elif focused is entry.fields.RcvNrText:
                if entry.fields.RcvNrText.text() == "":
                    entry.make_button_green(entry.esm_dict["AGN"])
                    buttons_to_send.append(entry.esm_dict["AGN"])
                else:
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
                        if button == entry.esm_dict["HISCALL"]:
                            entry.esm_call_sent = entry.callsign.text()
                            entry.process_function_key(button, rttysendrx=False)
                            continue
                        entry.process_function_key(button)
        else:
            if focused is entry.callsign:
                if len(entry.callsign.text()) > 2:
                    entry.make_button_green(entry.esm_dict["MYCALL"])
                    buttons_to_send.append(entry.esm_dict["MYCALL"])

            elif focused is entry.fields.RcvNrText:
                if entry.fields.RcvNrText.text() == "":
                    entry.make_button_green(entry.esm_dict["AGN"])
                    buttons_to_send.append(entry.esm_dict["AGN"])
                else:
                    entry.make_button_green(entry.esm_dict["EXCH"])
                    buttons_to_send.append(entry.esm_dict["EXCH"])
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
        entry.contact["SNT"] = packet.get("RST_SENT", "599")
        entry.contact["RCV"] = packet.get("RST_RCVD", "599")

        sent_string = packet.get("STX_STRING", "")
        if sent_string != "":
            entry.contact["SentNr"] = sent_string
            entry.fields.SntNrText.setText(str(sent_string))
        else:
            entry.contact["SentNr"] = packet.get("STX", "000")
            entry.fields.SntNrText.setText(str(packet.get("STX", "000")))

        rx_string = packet.get("STATE", "")
        if rx_string != "":
            entry.contact["NR"] = rx_string
            entry.fields.RcvNrText.setText(str(rx_string))
        else:
            entry.contact["NR"] = packet.get("SRX", "000")
            entry.fields.RcvNrText.setText(str(packet.get("SRX", "000")))

        entry.contact["Mode"] = packet.get("MODE", "ERR")
        entry.contact["Freq"] = round(float(packet.get("FREQ", "0.0")) * 1000, 2)
        entry.contact["QSXFreq"] = round(float(packet.get("FREQ", "0.0")) * 1000, 2)
        entry.contact["Band"] = get_logged_band(
            str(int(float(packet.get("FREQ", "0.0")) * 1000000))
        )
        entry.save_contact()

    def populate_history_info_line(self, entry):
        """Show history info if available."""
        parent = self.parent
        result = parent.database.fetch_call_history(entry.callsign.text())
        if result:
            entry.history_info.setText(
                f"{result.get('Call', '')}, {result.get('Name', '')}, "
                f"{result.get('State', '')}, {result.get('UserText', '...')}"
            )
        else:
            entry.history_info.setText("")

    def check_call_history(self, entry):
        """Prefill the received exchange from the call history file."""
        parent = self.parent
        result = parent.database.fetch_call_history(entry.callsign.text())
        if result:
            entry.history_info.setText(f"{result.get('UserText', '')}")
            if entry.fields.RcvNrText.text() == "":
                entry.fields.RcvNrText.setText(f"{result.get('State', '')}")
