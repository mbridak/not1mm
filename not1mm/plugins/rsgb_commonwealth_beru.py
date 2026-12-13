"""RSGB Commonwealth (BERU) Contest

Find rules at: https://www.rsgbcc.org/hf/rules/2025/rcwc.shtml

80m to 10m, CW, once per band.  Only Commonwealth Call Area stations may
enter, and a contact inside the entrant's own call area does not count; the
seven UK home nations do not count against each other either, but an HQ
station may be worked by anyone.  A contact is 5 points within a continent and
10 across it, plus 20 bonus points for each of the first three contacts with a
Commonwealth Call Area on each band.  There are no multipliers, so the score is
the sum of the points.

Only the parts that differ from :mod:`not1mm.lib.contest` are here.
"""

import re

from not1mm.lib.contest import ContestBase
from not1mm.lib.fields import DEFAULT_ENTRY_WINDOW

# The seven UK home nations / crown dependencies listed in rule 4(d).
# Contacts between any two of these areas score nothing unless the
# distant station is an HQ station.
HOME_NATIONS = frozenset(("G", "GD", "GI", "GJ", "GM", "GU", "GW"))

# Primary prefixes of the RSGB Commonwealth Call Areas list, in the
# country file's spelling (the row's CountryPrefix is one of these):
# https://www.rsgbcc.org/hf/information/codes.shtml
COMMONWEALTH_PREFIXES = frozenset(
    (
        "1S",
        "3B6",
        "3B8",
        "3B9",
        "3D2",
        "3D2/c",
        "3D2/r",
        "3DA",
        "4S",
        "5B",
        "5H",
        "5N",
        "5V",
        "5W",
        "5X",
        "5Z",
        "6Y",
        "7P",
        "7Q",
        "8P",
        "8Q",
        "8R",
        "9G",
        "9H",
        "9J",
        "9L",
        "9M2",
        "9M6",
        "9V",
        "9X",
        "9Y",
        "A2",
        "A3",
        "AP",
        "C2",
        "C5",
        "C6",
        "C9",
        "CY0",
        "CY9",
        "E5/n",
        "E5/s",
        "E6",
        "G",
        "GD",
        "GI",
        "GJ",
        "GM",
        "GU",
        "GW",
        "H4",
        "H40",
        "J3",
        "J6",
        "J7",
        "J8",
        "P2",
        "S2",
        "S7",
        "T2",
        "T30",
        "T31",
        "T32",
        "T33",
        "TJ",
        "TR",
        "V2",
        "V3",
        "V4",
        "V5",
        "V8",
        "VE",
        "VK",
        "VK0H",
        "VK0M",
        "VK9C",
        "VK9L",
        "VK9M",
        "VK9N",
        "VK9W",
        "VK9X",
        "VP2E",
        "VP2M",
        "VP2V",
        "VP5",
        "VP6",
        "VP6/d",
        "VP8",
        "VP8/g",
        "VP8/h",
        "VP8/o",
        "VP8/s",
        "VP9",
        "VQ9",
        "VU",
        "VU4",
        "VU7",
        "YJ",
        "ZB",
        "ZC4",
        "ZD7",
        "ZD8",
        "ZD9",
        "ZF",
        "ZK3",
        "ZL",
        "ZL7",
        "ZL8",
        "ZL9",
        "ZS",
        "ZS8",
    )
)


# Call area extraction for countries that contain multiple call areas.
CANADA_CALLAREA_RE = re.compile(r"^(V[EOY][0-9])")
AUSTRALIA_CALLAREA_RE = re.compile(r"^(VK9[CLMNWX]|VK[0-9])")
SOUTHAFRICA_CALLAREA_RE = re.compile(r"^(ZS[0-8])")
NEWZEALAND_CALLAREA_RE = re.compile(r"^(ZL[0-9])")

HQ_EXCHANGE_RE = re.compile(r"\bHQ\b", re.IGNORECASE)

# Portable markers that don't indicate the operating location,
# mirroring lib.ham_utility.calculate_wpx_prefix.
PORTABLE_SUFFIXES = [
    "M",
    "MM",
    "P",
    "QRP",
    "A",
    "J",
    "LH",
    "LGT",
    "LS",
    "NLD",
    "T",
    "R",
    "TR",
]


def get_base_call(call: str) -> str:
    """Return the callsign identifying the operating location.

    Strips portable markers and prefers a portable prefix (VE3/G4ABC -> VE3).

    Parameters
    ----------
    call : str
    The callsign to reduce to its base form.

    Returns
    -------
    str
    The base callsign.
    """

    base_call = str(call).upper().strip()
    if not base_call:
        return ""
    for suffix in PORTABLE_SUFFIXES:
        base_call = re.sub("/" + suffix + "$", "", base_call)
    if "/" in base_call:
        parts = [part for part in base_call.split("/") if part]
        with_digit = [
            part
            for part in parts
            if any(char.isdigit() for char in part)
            and any(char.isalpha() for char in part)
        ]
        if len(with_digit) > 1:
            return min(with_digit, key=len)
        if with_digit:
            return with_digit[0]
        if parts:
            return max(parts, key=len)
        return ""
    return base_call


def is_hq_station(exchange: str) -> bool:
    """Is the received exchange an HQ station's?

    HQ stations identify by sending 'HQ' after their serial number, and the
    token has to stand alone: "12HQ3" is not one.
    """
    return bool(HQ_EXCHANGE_RE.search(str(exchange)))


class Contest(ContestBase):
    """RSGB Commonwealth (BERU) Contest."""

    DisplayName = "RSGB Commonwealth BERU"
    CabrilloName = "RSGB-COMMONWEALTH"
    Mode = "CW"  # CW SSB BOTH RTTY
    EXCHANGE_HINT = "#"
    # The exchange is a serial, so "#" is what an empty setup sends.
    DefaultContestExchange = "#"
    DupeType = 2  # work each band once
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
        "M2",
        "PTS",
    ]
    # The RSGB header has no GRID-LOCATOR line.
    WritesGridLocator = False
    SendsRTCScore = True

    def get_commonwealth_area(self, contact) -> str | None:
        """Return an identifier for the Commonwealth Call Area of a contact.

        Countries containing multiple call areas are identified by their call
        area prefix, everything else by its primary prefix.
        """
        base_call = get_base_call(contact.get("Call", ""))
        for pattern in (
            CANADA_CALLAREA_RE,
            AUSTRALIA_CALLAREA_RE,
            SOUTHAFRICA_CALLAREA_RE,
            NEWZEALAND_CALLAREA_RE,
        ):
            match = pattern.match(base_call)
            if match:
                return match.group(1)
        return contact.get("CountryPrefix") or None

    def scoring_info(self, contact) -> dict | None:
        """Gather all information needed to score *contact*.

        Returns a dict with keys eligible, same_continent, hq_station, or None
        when either callsign cannot be resolved to an entity.
        """
        hq_station = is_hq_station(str(contact.get("NR", "")))

        my_continent = self.station_info.get("Continent", "")
        their_continent = contact.get("Continent", "")
        their_prefix = contact.get("CountryPrefix", "")

        my_area = self.get_commonwealth_area(self.station_info)
        their_area = self.get_commonwealth_area(contact)

        eligible = hq_station or their_prefix in COMMONWEALTH_PREFIXES

        # Rule 4(b): no contacts within your own call area.
        # Rule 4(e): HQ stations may be contacted even in your own call area.
        if my_area is not None and my_area == their_area and not hq_station:
            eligible = False

        # Rule 4(d): QSOs between the seven home nations don't count,
        # unless the distant station is an HQ station.
        if not hq_station and my_area in HOME_NATIONS and their_area in HOME_NATIONS:
            eligible = False

        return {
            "eligible": eligible,
            "same_continent": my_continent == their_continent,
            "hq_station": hq_station,
        }

    def bonus_count_before_me(self) -> int:
        """Earlier contacts on this band that earned a Commonwealth bonus."""
        contact = self.parent.contact
        band = float(contact.get("Band", 0))
        time_stamp = contact.get("TS", "")
        query = (
            "select count(*) as bonus_count from dxlog "
            f"where Band={band} and IsMultiplier2=1 "
            f"and TS < '{time_stamp}' "
            f"and ContestNR = {self.parent.pref.get('contest', '1')};"
        )
        result = self.parent.database.exec_sql(query)
        return int(result.get("bonus_count", 0))

    def set_contact_vars(self):
        """The exchange, and the per-band Commonwealth Call Area bonus."""
        parent = self.parent
        parent.contact["SNT"] = parent.fields.SNTText.text()
        parent.contact["RCV"] = parent.fields.RCVText.text()
        parent.contact["SentNr"] = parent.fields.SntNrText.text()
        parent.contact["NR"] = parent.fields.RcvNrText.text()
        parent.contact["IsMultiplier1"] = 0
        info = self.scoring_info(parent.contact)
        if info is not None and info["eligible"]:
            # IsMultiplier2 marks a contact earning one of the three
            # per-band Commonwealth Call Area bonuses.
            if self.bonus_count_before_me() < 3:
                parent.contact["IsMultiplier2"] = 1
            else:
                parent.contact["IsMultiplier2"] = 0
        else:
            parent.contact["IsMultiplier2"] = 0

    def points(self, contact):
        """5 within a continent, 10 across it, 20 more for a bonus contact."""
        info = self.scoring_info(contact)
        if info is None or not info["eligible"]:
            return 0

        if info["same_continent"]:
            contact_points = 5
        else:
            contact_points = 10

        # Rule 8(c): 20 additional points for each of the first three
        # contacts with a Commonwealth Call Area on each band.
        if int(contact.get("IsMultiplier2", 0)) == 1:
            contact_points += 20
        return contact_points

    def recalculate_mults(self):
        """Replay the log to recompute the points and the per-band bonuses."""
        parent = self.parent
        all_contacts = parent.database.fetch_all_contacts_asc()
        bonus_counts = {}
        worked = set()
        for contact in all_contacts:
            key = (contact.get("Call", ""), contact.get("Band", ""))
            is_dupe = key in worked
            worked.add(key)
            parent.contact_is_dupe = 1 if is_dupe else 0
            info = self.scoring_info(contact)
            earns_bonus = 0
            # A duplicate is not a valid contact, so it neither scores nor
            # takes one of the three bonus places on the band.
            if not is_dupe and info is not None and info["eligible"]:
                band = float(contact.get("Band", 0))
                count = bonus_counts.get(band, 0)
                if count < 3:
                    earns_bonus = 1
                bonus_counts[band] = count + 1
            contact["IsMultiplier1"] = 0
            contact["IsMultiplier2"] = earns_bonus
            contact["Points"] = 0 if is_dupe else self.points(contact)
            parent.database.change_contact(contact)
