"""A sad collection of maybe useful things."""

import logging
import re
import socket
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from math import asin, atan2, cos, pi, radians, sin, sqrt

logger = logging.getLogger(__name__)


def calculate_wpx_prefix(the_call: str) -> str:
    """Calculate a WPX Prefix"""
    if not the_call:
        return ""
    if the_call in ["OPON", "CW", "SSB", "RTTY"]:
        return ""
    suffix_to_ignore = [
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
    for suffix in suffix_to_ignore:
        the_call = re.sub("/" + suffix + "$", "", the_call)
    result = None
    working_call = the_call.split("/")
    if len(working_call) > 1:
        result = min(working_call, key=len)
        if not result.isnumeric():
            if any(chr.isdigit() for chr in result):
                return result
            return result + "0"

    working_call = max(working_call, key=len)
    last_digit = re.match(".+([0-9])[^0-9]*$", working_call)
    if last_digit is None:
        return working_call[0:2] + "0"
    position = last_digit.start(1)
    prefix = working_call[: position + 1]
    if not result:
        return prefix
    return prefix[:-1] + result


def gridtolatlon(maiden):
    """
    Converts a maidenhead gridsquare to a latitude longitude pair.
    """
    try:
        maiden = str(maiden).strip().upper()

        chars_in_grid_square = len(maiden)
        if not 8 >= chars_in_grid_square >= 2 and chars_in_grid_square % 2 == 0:
            return 0, 0

        lon = (ord(maiden[0]) - 65) * 20 - 180
        lat = (ord(maiden[1]) - 65) * 10 - 90

        if chars_in_grid_square >= 4:
            lon += (ord(maiden[2]) - 48) * 2
            lat += ord(maiden[3]) - 48

        if chars_in_grid_square >= 6:
            lon += (ord(maiden[4]) - 65) / 12 + 1 / 24
            lat += (ord(maiden[5]) - 65) / 24 + 1 / 48

        if chars_in_grid_square >= 8:
            lon += (ord(maiden[6])) * 5.0 / 600
            lat += (ord(maiden[7])) * 2.5 / 600

        logger.debug("lat:%d lon:%d", lat, lon)
        return round(lat, 4), round(lon, 4)
    except IndexError:
        return 0, 0


@dataclass(frozen=True)
class BandDef:
    """A radio amateur band.

    band_mhz is the canonical DXLOG.Band value (independent of band edges).
    cw_edge is the first kHz above the CW sub-band, ssb_edge the first kHz of
    the SSB sub-band; the range between them is digital.  Zero means the band
    has no such plan.
    """

    start: float  # kHz
    end: float  # kHz
    name: str  # the ADIF name, lower cased: "40m", "13cm"
    band_mhz: float
    edi_name: str  # the EDI PBand value: "144 MHz", "1,3 GHz"
    cw_khz: int
    cw_edge: float
    digi_khz: int
    ssb_edge: float
    ssb_khz: int


BANDS: tuple[BandDef, ...] = (
    #       start (kHz)     end (kHz)      name      band_mhz   edi_name    cw_khz     cw_edge  digi_khz  ssb_edge  ssb_khz
    #       -------------  --------------  --------  ---------  ----------  ---------  -------  --------  --------  -------
    BandDef(        135.7,          137.8,  "2190m",     0.137,    "2190m",         0,       0,        0,        0,       0),
    BandDef(        472.0,          479.0,   "630m",     0.472,     "630m",         0,       0,        0,        0,       0),
    BandDef(        501.0,          504.0,   "560m",     0.502,     "560m",         0,       0,        0,        0,       0),
    BandDef(      1_800.0,        2_000.0,   "160m",       1.8,  "1,8 MHz",      1830,    1838,     1805,     1840,    1840),
    BandDef(      3_500.0,        4_000.0,    "80m",       3.5,  "3,5 MHz",      3530,    3580,     3559,     3600,    3970),
    BandDef(      5_060.0,        5_450.0,    "60m",       5.0,  "5,3 MHz",      5332,       0,     5373,        0,    5405),
    BandDef(      7_000.0,        7_300.0,    "40m",       7.0,    "7 MHz",      7030,    7040,     7040,     7050,    7250),
    BandDef(     10_100.0,       10_150.0,    "30m",      10.0, "10,1 MHz",    10_130,  10_136,   10_130,        0,  10_130),
    BandDef(     14_000.0,       14_350.0,    "20m",      14.0,   "14 MHz",    14_030,  14_070,   14_070,   14_100,  14_250),
    BandDef(     18_068.0,       18_168.0,    "17m",      18.0, "18,1 MHz",    18_080,  18_095,   18_100,   18_110,  18_150),
    BandDef(     21_000.0,       21_450.0,    "15m",      21.0,   "21 MHz",    21_065,  21_070,   21_070,   21_150,  21_200),
    BandDef(     24_890.0,       24_990.0,    "12m",      24.0, "24,9 MHz",    24_911,  24_915,   24_920,   24_930,  24_970),
    BandDef(     28_000.0,       29_700.0,    "10m",      28.0,   "28 MHz",    28_065,  28_070,   28_070,   28_300,  28_400),
    BandDef(     40_000.0,       45_000.0,     "8m",      40.0,       "8m",         0,       0,        0,        0,       0),
    BandDef(     50_000.0,       54_000.0,     "6m",      50.0,   "50 MHz",    50_030,       0,   50_300,        0,  50_125),
    BandDef(     54_000.0,       69_900.0,     "5m",      54.0,       "5m",         0,       0,        0,        0,       0),
    BandDef(     70_000.0,       71_000.0,     "4m",      70.0,   "70 MHz",    70_030,       0,   70_300,        0,  70_125),
    BandDef(    144_000.0,      148_000.0,     "2m",     144.0,  "144 MHz",   144_030,       0,  144_144,        0, 144_250),
    BandDef(    222_000.0,      225_000.0,  "1.25m",     222.0,  "222 MHz",   222_100,       0,  222_070,        0, 222_100),
    BandDef(    420_000.0,      450_000.0,   "70cm",     432.0,  "432 MHz",   432_070,       0,  432_200,        0, 432_100),
    BandDef(    902_000.0,      928_000.0,   "33cm",     902.0,  "902 MHz",   902_100,       0,  902_100,        0, 902_100),
    BandDef(  1_240_000.0,    1_300_000.0,   "23cm",    1296.0,  "1,3 GHz", 1_296_100,       0,1_296_100,        0,1_296_100),
    BandDef(  2_300_000.0,    2_450_000.0,   "13cm",    2300.0,  "2,3 GHz",         0,       0,        0,        0,       0),
    BandDef(  3_300_000.0,    3_500_000.0,    "9cm",    3300.0,  "3,4 GHz",         0,       0,        0,        0,       0),
    BandDef(  5_650_000.0,    5_925_000.0,    "6cm",    5760.0,  "5,7 GHz", 5_760_100,       0,5_760_100,        0,5_760_100),
    BandDef( 10_000_000.0,   10_500_000.0,    "3cm",   10368.0,   "10 GHz",10_368_100,       0,10_368_100,       0,10_368_100),
    BandDef( 24_000_000.0,   24_250_000.0, "1.25cm",  24_000.0,   "24 GHz",         0,       0,        0,        0,       0),
    BandDef( 47_000_000.0,   47_200_000.0,    "6mm",  47_000.0,   "47 GHz",         0,       0,        0,        0,       0),
    BandDef( 75_500_000.0,   81_000_000.0,    "4mm",  75_500.0,   "76 GHz",         0,       0,        0,        0,       0),
    BandDef(119_980_000.0,  123_000_000.0,  "2.5mm", 119_980.0,  "120 GHz",         0,       0,        0,        0,       0),
    BandDef(134_000_000.0,  149_000_000.0,    "2mm", 134_000.0,  "144 GHz",         0,       0,        0,        0,       0),
    BandDef(241_000_000.0,  250_000_000.0,    "1mm", 241_000.0,  "248 GHz",         0,       0,        0,        0,       0),
    BandDef(300_000_000.0, 7500_000_000.0,  "submm", 300_000.0,    "submm",         0,       0,        0,        0,       0),
)  # fmt: skip

_UNKNOWN_BAND = BandDef(0.0, 1.0, "unknown", 0.0, "unknown", 0, 0, 0, 0, 0)
_BY_BAND_NAME: dict[str, BandDef] = {b.name: b for b in BANDS}
_BY_BAND_MHZ: dict[float, BandDef] = {b.band_mhz: b for b in BANDS}
# "40m", "70cm", "1.25m", "6mm", and the "75mc" some files write.
_BAND_TOKEN = re.compile(r"^\d+(?:\.\d+)?(?:m|cm|mm|mc)$", re.IGNORECASE)
_BAND_NUMBER = re.compile(r"^\d+(?:\.\d+)?$")


def khz2banddef(freq_khz: Decimal, unknown_band=False) -> BandDef | None:
    """Convert a frequency in kHz into a BandDef.

    Returns None if the frequency is out of band unless unknown_band is True,
    then returns _UNKNOWN_BAND (a 1 kHz window at 0 Hz).
    """
    for b in BANDS:
        if b.start <= freq_khz < b.end:
            return b
    if unknown_band:
        return _UNKNOWN_BAND
    return None


def mode_from_freq(freq_khz) -> str:
    """The CW, SSB or DIGI sub-band a frequency is in, or "" if unknown.

    Uses the band's ``cw_edge`` (first kHz above CW) and ``ssb_edge`` (first
    kHz of SSB); a zero edge means the band has no such plan.
    """
    freq = Decimal(str(freq_khz))
    band = khz2banddef(freq)
    if band is None or not band.cw_edge:
        return ""
    if freq < Decimal(str(band.cw_edge)):
        return "CW"
    if band.ssb_edge and freq >= Decimal(str(band.ssb_edge)):
        return "SSB"
    return "DIGI"


def band2banddef(band_name: str, unknown_band=False) -> BandDef | None:
    """Look up band data for a given band name."""
    if band := _BY_BAND_NAME.get(band_name):
        return band
    if unknown_band:
        return _UNKNOWN_BAND
    return None


def band_name_for_mhz(freq_mhz) -> str:
    """Convert a frequency in MHz to its canonical ADIF band name.

    Returns "" when the value is not a valid frequency or is out of band.
    """
    try:
        mhz = Decimal(str(freq_mhz))
    except (ValueError, TypeError, ArithmeticError):
        return ""
    if not mhz.is_finite() or mhz <= 0:
        return ""
    band = khz2banddef(mhz * 1000)
    return band.name if band else ""


def getband(freq_hz: str) -> str:
    """Convert a (string) frequency in Hz into a band name.

    Returns "" if the frequency is out of band.
    """
    band = khz2banddef(Decimal(freq_hz) / 1000)
    if band:
        return band.name
    return ""


def get_logged_band(freq_hz: str) -> str:
    """Convert a (string) frequency in Hz into a band_mhz (canonical DXLOG value).

    Returns "0.0" if the frequency is out of band.
    """
    band = khz2banddef(Decimal(freq_hz) / 1000)
    if band:
        return str(band.band_mhz)
    return "0.0"


def get_adif_band(freq_mhz: Decimal) -> str:
    """Convert a frequency in MHz into a band name.

    Returns "" if the frequency is out of band.
    """
    band = khz2banddef(freq_mhz * 1000)
    if band:
        return band.name
    return ""


def get_not1mm_band(band: str) -> float:
    """Convert band name into band_mhz (canonical DXLOG value).

    Returns 0.0 if the band is unknown.
    """
    b = _BY_BAND_NAME.get(band)
    return b.band_mhz if b else 0.0


def parse_band(token: str) -> float:
    """A band token as not1mm's canonical MHz, or 0.0 when it is not a band.

    ``40m``, ``70cm`` and ``160M`` are band names.  A bare number is a meter
    band name first, which is what UDC files mean by ``10`` and ``40``; when
    the number is not a band name (``7``, ``3.5``, ``420``) it is a frequency
    in MHz, the spelling N1MM's ``PointsMultByBand`` uses, resolved to the
    band whose range contains it (``420`` and ``1240`` are 70cm and 23cm).

    Four numbers are both a meter name and a frequency: ``5`` (5m/60m),
    ``10`` (10m/30m), ``40`` (40m/8m) and ``60`` (60m/5m).  The meter name
    wins.  For the numeric reading write ``5.0``, ``10.0`` or ``40.0`` (or
    the band names ``60m``, ``30m``, ``8m``).
    """
    text = str(token).strip().casefold()
    if not text:
        return 0.0
    if _BAND_TOKEN.match(text):
        return get_not1mm_band(text)

    if _BAND_NUMBER.match(text):
        mhz = get_not1mm_band(text + "m")
        if mhz:
            return mhz

    try:
        mhz = float(text)
    except ValueError:
        return 0.0
    if not 0 < mhz < 1_000_000:
        return 0.0
    # A canonical value first ("10.0" is 30m, "18" is 17m), then the band
    # whose start/end range contains it ("420" is 70cm).
    band = _BY_BAND_MHZ.get(mhz)
    if band is not None:
        return band.band_mhz
    band = khz2banddef(Decimal(str(mhz)) * 1000)
    return band.band_mhz if band is not None else 0.0


def band_mhz_of(band) -> float:
    """Coerce a stored Band value into MHz.

    The DXLOG.Band column holds a MHz float, but on the live logging path
    :func:`get_logged_band` yields its string form ("7.0"). Plugins that compare
    a contact's band must normalise first, or the comparison silently fails.
    Returns 0.0 when the value cannot be interpreted.
    """
    try:
        return float(band)
    except (TypeError, ValueError):
        return 0.0


def fakefreq(band_name: str, mode: str) -> str:
    """Return a sensible kHz-as-string frequency for cabrillo/ADIF when the rig is offline.

    Looks up by ADIF band name (e.g., "20m"). Returns "" if band name is unknown
    or the band has no fakefreq (cw_khz == 0). Unknown modes default to CW.
    """
    b = _BY_BAND_NAME.get(band_name)
    if b is None or b.cw_khz == 0:
        return ""
    mode_idx = {"CW": 0, "RTTY": 1, "DG": 1, "PH": 2, "FT8": 1, "SSB": 2, "FM": 2}.get(
        mode, 0
    )
    return [str(b.cw_khz), str(b.digi_khz), str(b.ssb_khz)][mode_idx]


def has_internet():
    """
    Connect to a main DNS server to check connectivity.
    """
    try:
        socket.create_connection(("1.1.1.1", 53))
        return True
    except OSError:
        pass
    return False


def update_time() -> None:
    """
    Returns UTC time '2026-07-29 18:30:53'
    """
    # _now = datetime.now(tz=datetime.UTC).isoformat(" ")[5:19].replace("-", "/")
    _utcnow = datetime.now(datetime.UTC).isoformat(" ")[0:19]
    # self.localtime.setText(now)
    # self.utctime.setText(utcnow)
    return _utcnow


def haversine(lon1, lat1, lon2, lat2):
    """
    Calculate the great circle distance in kilometers between two points
    on the earth (specified in decimal degrees)
    """
    # convert degrees to radians
    lon1, lat1, lon2, lat2 = map(radians, [lon1, lat1, lon2, lat2])

    # haversine formula
    dlon = lon2 - lon1
    dlat = lat2 - lat1
    aye = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    cee = 2 * asin(sqrt(aye))
    arrgh = 6372.8  # Radius of earth in kilometers.
    return cee * arrgh


def bearing(grid1: str, grid2: str) -> float:
    """
    Calculate bearing to contact
    Takes Yourgrid, Theirgrid, returns a float
    """
    lat1, lon1 = gridtolatlon(grid1)
    lat2, lon2 = gridtolatlon(grid2)
    lat1 = radians(lat1)
    lon1 = radians(lon1)
    lat2 = radians(lat2)
    lon2 = radians(lon2)
    londelta = lon2 - lon1
    why = sin(londelta) * cos(lat2)
    exs = cos(lat1) * sin(lat2) - sin(lat1) * cos(lat2) * cos(londelta)
    brng = atan2(why, exs)
    brng *= 180 / pi

    if brng < 0:
        brng += 360

    return round(brng)


def reciprocal(heading):
    """return back of the beam heading"""
    heading += 180
    if heading > 360:
        heading -= 360
    return heading


def bearing_with_latlon(grid1: str, lat2: float, lon2: float) -> float:
    """
    Calculate bearing to contact
    Takes Yourgrid, Theirgrid, returns a float
    """
    lat1, lon1 = gridtolatlon(grid1)
    logger.debug("lat1:%d lon1:%d lat2:%d lon2:%d", lat1, lon1, lat2, lon2)
    # lat2, lon2 = gridtolatlon(grid2)
    lat1 = radians(lat1)
    lon1 = radians(lon1)
    lat2 = radians(lat2)
    lon2 = radians(lon2)
    londelta = lon2 - lon1
    why = sin(londelta) * cos(lat2)
    exs = cos(lat1) * sin(lat2) - sin(lat1) * cos(lat2) * cos(londelta)
    brng = atan2(why, exs)
    brng *= 180 / pi

    if brng < 0:
        brng += 360

    return round(brng)


def distance(grid1: str, grid2: str) -> float:
    """
    Takes two maidenhead gridsquares and returns the distance between the two in kilometers.
    """
    lat1, lon1 = gridtolatlon(grid1)
    lat2, lon2 = gridtolatlon(grid2)
    return round(haversine(lon1, lat1, lon2, lat2))


def distance_with_latlon(grid1: str, lat2: float, lon2: float) -> float:
    """
    Takes two maidenhead gridsquares and returns the distance between the two in kilometers.
    """
    lat1, lon1 = gridtolatlon(grid1)
    logger.debug("lat1:%d lon1:%d lat2:%d lon2:%d", lat1, lon1, lat2, lon2)
    # lat2, lon2 = gridtolatlon(grid2)
    return round(haversine(lon1, lat1, lon2, lat2))


def extract_base_callsign(raw_call: str) -> str:
    # Split and ignore empty
    parts = [p.strip().upper() for p in raw_call.split("/") if p.strip()]

    if not parts:
        return ""
    if len(parts) == 1:
        return parts[0]

    # Filter out common operating/location suffixes
    common_suffixes = {
        "P",
        "M",
        "MM",
        "AM",
        "QRP",
        "R",
        "A",
        "B",
        "AE",
        "AG",
        "KT",
        "L",
        "T",
    }
    candidates = [p for p in parts if p not in common_suffixes] or parts

    # Prefer segments that contain both a letter and a digit
    valid_calls = [
        p for p in candidates if re.search(r"[A-Z]", p) and re.search(r"\d", p)
    ]
    pool = valid_calls if valid_calls else candidates

    # Return the longest segment
    # If there is a tie, return the last one (since prefixes come first)
    return max(pool, key=lambda x: (len(x), pool.index(x)))
