"""ALL ASIA SSB plugin

Find rules at: https://www.jarl.org/English/4_Library/A-4-3_Contests/aadx_eng.html

160/80/40/20/15/10m, RS + age (or 01), once per band.  Both the points and the
multiplier depend on which side of the contest the operator is on: from Asia
every station scores and each DXCC entity per band is a multiplier, from
outside only an Asian station scores and each Asian prefix per band is one.

Only the parts that differ from :mod:`not1mm.lib.contest` are here.
"""

from not1mm.lib.contest import ContestBase
from not1mm.lib.fields import DEFAULT_ENTRY_WINDOW
from not1mm.lib.ham_utility import calculate_wpx_prefix


class Contest(ContestBase):
    """All Asia DX, CW."""

    DisplayName = "AADX SSB"
    CabrilloName = "AADX-SSB"
    Mode = "SSB"
    EXCHANGE_HINT = "age (or 01)"
    SendsRTCScore = True
    Bands = (1.8, 3.5, 7, 14, 21, 28)
    EntryWindowInfo = DEFAULT_ENTRY_WINDOW
    LogInfo = [
        "YYYY-MM-DD HH:MM:SS",
        "Call",
        "Freq",
        "Snt",
        "Rcv",
        "SentNr",
        "RcvNr",
        "M1",
        "PTS",
    ]
    # The multiplier is a DXCC entity from Asia and an Asian prefix from
    # outside, so the key is a method; it counts once per band.  The score page
    # has always been told "wpxprefix", and keeps being told that.
    NumMults = 1
    Multiplier1Name = "WPXPrefix"
    MultSqlString = "WPXPrefix"
    IsMult1Per = 1
    # Which side of the contest we are on, worked out in init_contest.
    my_continent = ""
    my_country = ""

    def init_contest(self):
        """Set up the entry window, then work out which side we are on."""
        super().init_contest()
        self.my_country = self.station_info.get("CountryPrefix", "")
        self.my_continent = self.station_info.get("Continent", "")

    def points(self, contact):
        """Points for the contact being logged: a band matrix, by continent.

        The logged frequency decides the band: 160m is worth three times an
        ordinary band, 80m and 10m twice.
        """
        their_country = contact.get("CountryPrefix", "")
        if not their_country:
            return 0
        their_continent = contact.get("Continent", "")
        band = int(int(float(contact.get("Freq", 0))) / 1000)

        if self.my_country.upper() == their_country.upper():
            return 0

        # From Asia everyone scores; an outsider is worth more.
        if self.my_continent == "AS":
            multiplier = 3 if their_continent != "AS" else 1
        elif their_continent == "AS":
            # From outside, only an Asian station scores.
            multiplier = 1
        else:
            return 0
        if band == 1:
            return 3 * multiplier
        if band in (3, 28):
            return 2 * multiplier
        return multiplier

    def mult_value(self, slot, contact):
        """The multiplier key: a DXCC entity from Asia, an Asian prefix outside.

        The operator's own entity never counts, and from outside only an Asian
        station does -- which is what makes the key a method rather than a
        column.  The row carries the country prefix and the continent.
        """
        their_country = contact.get("CountryPrefix", "")
        if not their_country:
            return None
        if self.my_country.upper() == their_country.upper():
            return None
        if self.my_continent == "AS":
            return their_country or None
        if contact.get("Continent", "") != "AS":
            return None
        return calculate_wpx_prefix(contact.get("Call", "")) or None

    def show_mults(self):
        """The number of multipliers is the number of marked contacts.

        The key is conditional (an entity from Asia, a prefix from outside), so
        the log cannot be counted by one query; the marks are the count.
        """
        result = self.parent.database.fetch_mult_count(1)
        return int(result.get("count", 0)) if result else 0

    def mark_multipliers(self):
        """Set ``IsMultiplier1`` on the contact being logged.

        The two sides look the key up in different columns -- an entity or a
        prefix -- and that is a judge's decision, not a query the base can
        build from a declared type.
        """
        parent = self.parent
        contact = parent.contact
        their_country = contact.get("CountryPrefix", "")
        if not their_country:
            contact["IsMultiplier1"] = 0
            return
        if self.my_country.upper() == their_country.upper():
            contact["IsMultiplier1"] = 0
            return

        band = contact.get("Band")
        if self.my_continent == "AS":
            expression, value = "CountryPrefix", their_country
        else:
            if contact.get("Continent", "") != "AS":
                contact["IsMultiplier1"] = 0
                return
            expression = "WPXPrefix"
            value = calculate_wpx_prefix(contact.get("Call", ""))
        if not value:
            contact["IsMultiplier1"] = 0
            return
        result = parent.database.mult_key_exists(
            expression, value, ("Band",), band=band
        )
        contact["IsMultiplier1"] = 0 if result.get("count", 0) else 1

    def cabrillo_qso_line(self, contact):
        """The standard line, with the received age padded to two digits.

        The base's line ends with the received exchange padded to six columns;
        this replaces just that tail, so nothing else about the layout moves.
        """
        number = str(contact.get("NR", ""))
        line = super().cabrillo_qso_line(contact)
        return f"{line[: -len(number.ljust(6))]}{number.zfill(2).ljust(6)}"
