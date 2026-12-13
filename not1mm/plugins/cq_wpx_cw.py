"""CQ WPX CW plugin.

Find rules at: https://www.cqwpx.com/rules.htm

Presented by CQ Magazine, 0000 UTC Saturday to 2359 UTC Sunday in March.
    Bands:      160, 80, 40, 20, 15, 10m
    Exchange:   RST + serial number
    Work:       once per band
    QSO points: 6 per 160/80/40m contact with another continent,
                3 per 20/15/10m contact with another continent,
                1 for the same country,
                and for the same continent but another country it is 4 on
                the low bands and 2 on the high ones if you are in North
                America, otherwise 2 and 1.
    Multipliers: prefixes, counted once for the whole contest
    Cabrillo:   CQ-WPX-CW

Only the parts that differ from :mod:`not1mm.lib.contest` are here.
"""

from not1mm.lib.contest import ContestBase
from not1mm.lib.fields import DEFAULT_ENTRY_WINDOW


class Contest(ContestBase):
    """CQ WPX, CW."""

    DisplayName = "CQ WPX CW"
    CabrilloName = "CQ-WPX-CW"
    Mode = "CW"
    EXCHANGE_HINT = "#"
    DefaultContestExchange = "#"  # a serial number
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

        Depends on the two continents and, within a continent, on the band.
        Our own facts are on the station row; the worked station's come from
        the country file because a log's COUNTRYPREFIX is the prefix that was
        worked, not the entity's primary one.
        """
        my_country = self.station_info.get("CountryPrefix", "")
        my_continent = self.station_info.get("Continent", "")
        their_country = contact.get("CountryPrefix", "")
        their_continent = contact.get("Continent", "")
        band = int(int(float(contact.get("Freq", 0))) / 1000)
        if not their_continent:
            return 0

        if my_continent != their_continent:
            if band in [28, 21, 14]:
                return 3
            return 6
        if my_country.upper() == their_country.upper():
            return 1
        if my_continent == "NA":
            if band in [28, 21, 14]:
                return 2
            return 4
        if band in [28, 21, 14]:
            return 1
        return 2
