"""10 10 winter phone plugin

Find rules at: https://www.ten-ten.org/qso-party-rules

The exchange is a name, a 10-10 number and an SPC, all typed into one field.
Two points when there is a 10-10 number, one otherwise, and no multipliers.

Only the parts that differ from :mod:`not1mm.lib.contest` are here.
"""

from not1mm.lib.contest import ContestBase


class Contest(ContestBase):
    """10 10 winter phone."""

    DisplayName = "10 10 WINTER PHONE"
    CabrilloName = "10-10-WINTER-PHONE"
    Mode = "SSB"
    DupeType = 1  # once per contest
    EXCHANGE_HINT = "Name + 10-10# + SPC"
    SendsRTCScore = True
    Bands = (28,)
    # The whole exchange goes in Exchange1Text, whose
    # spaces are significant.
    SpaceKeepsFocus = ("Exchange1Text",)
    EntryWindowInfo = ("SNTText", 450, "RCVText", 450, "Exchange1Text", 615)
    FrameText = ("SNT", "RCV", "Name 1010# SPC")
    AccessibleNames = (
        "RST Sent",
        "RST Received",
        "Name 10 10 # SPC",
    )

    def validate(self, entry):
        """The exchange is a name, a 10-10 number and an SPC."""
        exchange = entry.fields.Exchange1Text.text().split()
        return (
            len(exchange) == 3
            and exchange[0].isalpha()
            and exchange[1].isdigit()
            and exchange[2].isalpha()
        )

    def set_contact_vars(self, contact, entry):
        """The whole exchange in NR, the name split out, and a validity check."""
        contact["SNT"] = entry.fields.SNTText.text()
        contact["RCV"] = entry.fields.RCVText.text()
        contact["NR"] = entry.fields.Exchange1Text.text()
        exchange = entry.fields.Exchange1Text.text().split()
        if len(exchange) == 3:
            contact["Name"] = exchange[0]
            contact["Comment"] = self.DisplayName

    def before_log_contact(self, contact, entry):
        if not self.validate(entry):
            self.parent.show_message_box("The exchange was invalid.")

    def points(self, contact):
        """Two points with a 10-10 number, one without.

        The exchange logged is read rather than the entry field, so an
        imported or re-scored log scores the same as a live one.
        """
        exchange = str(contact.get("NR", "")).upper().split()
        if len(exchange) == 3:
            try:
                if int(exchange[1]) > 0:
                    return 2
                return 1
            except ValueError:
                ...
        return 0
