"""CQ WPX RTTY plugin.

Find rules at: https://cqwpxrtty.com/rules.htm

Presented by CQ Magazine, 0000 UTC Saturday to 2359 UTC Sunday in September.
    Bands:      80, 40, 20, 15, 10m
    Exchange:   RST + serial number (the received one is what fldigi reports)
    Work:       once per band
    QSO points: 3 per 20/15/10m contact with another continent,
                6 per 80/40m contact with another continent,
                2 or 4 for the same continent but another country,
                and 1 or 2 for the same country, depending on the band.
    Multipliers: prefixes, counted once for the whole contest
    Cabrillo:   CQ-WPX-RTTY

Differs from the CW and SSB WPX contests in its scoring, in feeding the
receive field from fldigi rather than from the rig, and in sending the ESM
macros through fldigi instead of the function keys.

Only the parts that differ from :mod:`not1mm.lib.contest` are here.
"""

import logging

from not1mm.lib.contest import ContestBase
from not1mm.lib.fields import DEFAULT_ENTRY_WINDOW
from not1mm.lib.ham_utility import get_logged_band

logger = logging.getLogger(__name__)


class Contest(ContestBase):
    """CQ WPX, RTTY."""

    DisplayName = "CQ WPX RTTY"
    CabrilloName = "CQ-WPX-RTTY"
    Mode = "RTTY"
    EXCHANGE_HINT = "#"
    DefaultContestExchange = "#"  # a serial number
    SendsRTCScore = True
    SupportsFT8 = True
    Bands = (3.5, 7, 14, 21, 28)
    EntryWindowInfo = DEFAULT_ENTRY_WINDOW
    LogInfo = [
        "YYYY-MM-DD HH:MM:SS",
        "Call",
        "Freq",
        "Snt",
        "Rcv",
        "SentNr",
        "RcvNr",
        "WPX",
        "M1",
        "PTS",
    ]
    NumMults = 1
    Multiplier1Name = "WPXPrefix"
    MultSqlString = "WPXPrefix"
    IsMult1Per = 4  # a prefix counts once for the whole contest

    def points(self, contact):
        """Points for the contact being logged.

        Contact points:
        - Different-country contacts within any continent (not just North
          America) get 2 or 4 points
        - Same-country contacts get 1 or 2 points depending on the band
        """
        my_country = self.station_info.get("CountryPrefix", "")
        my_continent = self.station_info.get("Continent", "")
        their_country = contact.get("CountryPrefix", "")
        their_continent = contact.get("Continent", "")
        band = int(int(float(contact.get("Freq", 0))) / 1000)
        if not their_continent:
            return 0

        # Different continent
        if my_continent != their_continent:
            if band in [28, 21, 14]:
                return 3
            return 6

        # Both in same country: rule V.B.3 pays one point on 28/21/14 MHz
        # and two points on 7 and 3.5 MHz.
        if my_country.upper() == their_country.upper():
            if band in [28, 21, 14]:
                return 1
            return 2

        if band in [28, 21, 14]:
            return 2
        return 4

    def ft8_handler(self, entry, packet: dict):
        """Log a QSO reported by WSJT-X or fldigi over UDP.

        WSJT-X sends ``STATION_CALLSIGN``/``SRX_STRING``; fldigi sends
        ``STX``/``SRX`` for the serials.  Both end up in the usual fields and
        the contact is saved without the operator touching anything.
        """
        logger.debug("%s", f"{packet=}")
        entry.callsign.setText(packet.get("CALL"))
        entry.contact["Call"] = packet.get("CALL", "")
        entry.contact["SNT"] = entry.fields.SNTText.text()
        entry.contact["RCV"] = entry.fields.RCVText.text()
        entry.contact["Exchange1"] = f"{packet.get('STATE', '')}".strip()
        entry.contact["ZN"] = packet.get("CQZ", "")
        entry.contact["Mode"] = packet.get("MODE", "ERR")
        entry.contact["Freq"] = round(float(packet.get("FREQ", "0.0")) * 1000, 2)
        entry.contact["QSXFreq"] = round(float(packet.get("FREQ", "0.0")) * 1000, 2)
        entry.contact["Band"] = get_logged_band(
            str(int(float(packet.get("FREQ", "0.0")) * 1000000))
        )
        logger.debug("%s", f"{entry.contact=}")
        entry.fields.SntNrText.setText(f"{packet.get('STX', '')}".strip())
        entry.fields.RcvNrText.setText(f"{packet.get('SRX', '')}".strip())
        entry.save_contact()

    def process_esm(self, entry, new_focused_widget=None, with_enter=False):
        """ESM state machine, sending the macros through fldigi.

        Both the sent and the received serial are part of the exchange here, so
        entering either one counts, and the macro text is handed to fldigi
        rather than typed into the function keys.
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

            elif focused in (entry.fields.SntNrText, entry.fields.RcvNrText):
                if (
                    entry.fields.RcvNrText.text() == ""
                    or entry.fields.SntNrText.text() == ""
                ):
                    entry.make_button_green(entry.esm_dict["AGN"])
                    buttons_to_send.append(entry.esm_dict["AGN"])
                elif (
                    entry.fields.SntNrText.text().isnumeric()
                    and entry.fields.RcvNrText.text().isalpha()
                ):
                    self._resend_corrected_call(entry, buttons_to_send)
                    entry.make_button_green(entry.esm_dict["QRZ"])
                    buttons_to_send.append(entry.esm_dict["QRZ"])
                    buttons_to_send.append("LOGIT")
                else:
                    entry.make_button_green(entry.esm_dict["AGN"])
                    buttons_to_send.append(entry.esm_dict["AGN"])

            if with_enter is True and bool(len(buttons_to_send)):
                self._send_macros_through_fldigi(
                    entry, buttons_to_send, clear_call_sent=True
                )
        else:
            if focused is entry.callsign:
                if len(entry.callsign.text()) > 2:
                    entry.make_button_green(entry.esm_dict["MYCALL"])
                    buttons_to_send.append(entry.esm_dict["MYCALL"])

            elif focused in (entry.fields.SntNrText, entry.fields.RcvNrText):
                if (
                    entry.fields.RcvNrText.text() == ""
                    or entry.fields.SntNrText.text() == ""
                ):
                    entry.make_button_green(entry.esm_dict["AGN"])
                    buttons_to_send.append(entry.esm_dict["AGN"])
                elif (
                    entry.fields.SntNrText.text().isnumeric()
                    and entry.fields.RcvNrText.text().isalpha()
                ):
                    entry.make_button_green(entry.esm_dict["EXCH"])
                    buttons_to_send.append(entry.esm_dict["EXCH"])
                    buttons_to_send.append("LOGIT")
                else:
                    entry.make_button_green(entry.esm_dict["AGN"])
                    buttons_to_send.append(entry.esm_dict["AGN"])

            if with_enter is True and bool(len(buttons_to_send)):
                self._send_macros_through_fldigi(entry, buttons_to_send)

    def _send_macros_through_fldigi(
        self, entry, buttons_to_send, clear_call_sent=False
    ):
        """Log the contact and send the queued macros as one fldigi string."""
        parent = self.parent
        sendstring = ""
        for button in buttons_to_send:
            if not button:
                continue
            if button == "LOGIT":
                entry.save_contact()
                if clear_call_sent:
                    entry.esm_call_sent = ""
                continue
            if button == entry.esm_dict.get("HISCALL"):
                entry.esm_call_sent = entry.callsign.text()
            sendstring = f"{sendstring}{entry.process_macro(button.toolTip())} "
        parent.fldigi_util.send_string(sendstring)
