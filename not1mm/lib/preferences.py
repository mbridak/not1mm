"""
Single source of truth for reading and writing not1mm.json.

Exposes a Preferences class:
    Preferences.load() -> reads file, merges over _defaults, populates _data
    Preferences.data() -> live reference to the in-memory dict
    Preferences.save() -> atomic write of _data
"""

import logging
import os
from copy import deepcopy
from json import dumps, loads
from json.decoder import JSONDecodeError
from pathlib import Path

from not1mm import fsutils

logger = logging.getLogger(__name__)

SECTION_RADIOS = "radios"
SECTION_ROTATORS = "rotators"
SECTION_CLUSTERS = "clusters"

# Flat preferences that have moved into the instance sections (or were retired).
# They are migrated where still readable and then dropped on load, so they are
# not written back to the configuration file. Add removed settings here.
LEGACY_KEYS_TO_REMOVE = (
    "sounddevice",
    "CAT_ip",
    "CAT_port",
    "CAT_polldelta",
    "userigctld",
    "useflrig",
    "usetci",
    "cwip",
    "cwport",
    "cwtype",
    "rotctld_address",
    "rotctld_port",
    "cluster_server",
    "cluster_port",
    "cluster_login",
    "cluster_password",
    "cluster_filter",
    "cluster_mode",
)

CAT_TYPES = ("rigctld", "flrig", "tci", "none")
CW_TYPES = ("none", "cwdaemon", "winkeyer", "winkeyer_serial", "cat")
CW_KEY_MODES = ("Iambic B", "Iambic A", "Ultimatic", "Bug Mode")
CW_KEY_OUTS = ("Key Out 1", "Key Out 2", "Both")
_LEGACY_CW_TYPES = {0: "none", 1: "cwdaemon", 2: "winkeyer", 3: "cat"}


def default_radio_entry(name: str = "Radio 1") -> dict:
    """Return a new radio configuration entry with defaults."""
    return {
        "name": name,
        "cat": "none",
        "host": "localhost",
        "port": 4532,
        "poll_interval": 500,
        "cw_type": "none",
        "cw_host": "localhost",
        "cw_port": 6789,
        "cw_serial_port": "/dev/ttyUSB0",
        "cw_key_mode": "Iambic B",
        "cw_key_out": "Key Out 1",
        "cw_paddle_swap": False,
        "cw_auto_space": False,
        "cw_ct_spacing": False,
        "sound_output": "default",
        "sound_input": "default",
    }


def default_rotator_entry(name: str = "Rotator 1") -> dict:
    """Return a new rotator configuration entry with defaults."""
    return {
        "name": name,
        "host": "localhost",
        "port": 4533,
    }


def default_cluster_entry(name: str = "Cluster 1") -> dict:
    """Return a new cluster configuration entry with defaults."""
    return {
        "name": name,
        "host": "dxc.nc7j.com",
        "port": 7373,
        "login": "",
        "password": "",
        "filter": "Set DX Filter SpotterCont=NA",
        "mode": "OPEN",
    }


def _text(value: object, default: str) -> str:
    if value is None:
        return default
    text = str(value).strip()
    return text or default


def _integer(value: object, default: int) -> int:
    if isinstance(value, bool):
        return default
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if number > 0 else default


def normalize_cat(value: object, default: str = "none") -> str:
    """Normalize a CAT backend name, treating legacy ``fake`` as ``none``.

    Legacy compatibility: the ``fake`` alias predates the ``none`` value and
    can be removed once all existing installations have been migrated.
    """
    if isinstance(value, str):
        cat = value.strip().lower()
        if cat == "fake":
            cat = "none"
        if cat in CAT_TYPES:
            return cat
    return default


def normalize_cw_type(value: object, default: str = "none") -> str:
    """Normalize a CW keying type in either string or legacy numeric form.

    Legacy compatibility: numeric CW type values come from the old flat
    configuration and can be removed once all existing installations have
    been migrated.
    """
    if isinstance(value, str):
        cw_type = value.strip().lower()
        if cw_type in CW_TYPES:
            return cw_type
        try:
            value = int(cw_type)
        except ValueError:
            return default
    if isinstance(value, int) and not isinstance(value, bool):
        return _LEGACY_CW_TYPES.get(value, default)
    return default


def normalize_radio_entry(key: str, entry: object) -> dict:
    """Return a complete radio entry, preserving known values and defaults."""
    defaults = default_radio_entry(_text(key, "Radio 1"))
    if not isinstance(entry, dict):
        return defaults
    return {
        "name": _text(entry.get("name"), defaults["name"]),
        "cat": normalize_cat(entry.get("cat"), defaults["cat"]),
        "host": _text(entry.get("host"), defaults["host"]),
        "port": _integer(entry.get("port"), defaults["port"]),
        "poll_interval": _integer(
            entry.get("poll_interval"), defaults["poll_interval"]
        ),
        "cw_type": normalize_cw_type(entry.get("cw_type"), defaults["cw_type"]),
        "cw_host": _text(entry.get("cw_host"), defaults["cw_host"]),
        "cw_port": _integer(entry.get("cw_port"), defaults["cw_port"]),
        "cw_serial_port": _text(
            entry.get("cw_serial_port"), defaults["cw_serial_port"]
        ),
        "cw_key_mode": (
            entry.get("cw_key_mode")
            if entry.get("cw_key_mode") in CW_KEY_MODES
            else defaults["cw_key_mode"]
        ),
        "cw_key_out": (
            entry.get("cw_key_out")
            if entry.get("cw_key_out") in CW_KEY_OUTS
            else defaults["cw_key_out"]
        ),
        "cw_paddle_swap": bool(entry.get("cw_paddle_swap", False)),
        "cw_auto_space": bool(entry.get("cw_auto_space", False)),
        "cw_ct_spacing": bool(entry.get("cw_ct_spacing", False)),
        "sound_output": _text(entry.get("sound_output"), defaults["sound_output"]),
        "sound_input": _text(entry.get("sound_input"), defaults["sound_input"]),
    }


def normalize_rotator_entry(key: str, entry: object) -> dict:
    """Return a complete rotator entry, preserving known values and defaults."""
    defaults = default_rotator_entry(_text(key, "Rotator 1"))
    if not isinstance(entry, dict):
        return defaults
    return {
        "name": _text(entry.get("name"), defaults["name"]),
        "host": _text(entry.get("host"), defaults["host"]),
        "port": _integer(entry.get("port"), defaults["port"]),
    }


def normalize_cluster_entry(key: str, entry: object) -> dict:
    """Return a complete cluster entry, preserving known values and defaults."""
    defaults = default_cluster_entry(_text(key, "Cluster 1"))
    if not isinstance(entry, dict):
        return defaults
    mode = _text(entry.get("mode"), defaults["mode"]).upper()
    filter_value = entry.get("filter")
    if filter_value is None:
        filter_value = defaults["filter"]
    else:
        filter_value = str(filter_value).strip()
    return {
        "name": _text(entry.get("name"), defaults["name"]),
        "host": _text(entry.get("host"), defaults["host"]),
        "port": _integer(entry.get("port"), defaults["port"]),
        "login": _text(entry.get("login"), defaults["login"]),
        "password": _text(entry.get("password"), defaults["password"]),
        "filter": filter_value,
        "mode": mode,
    }


def _normalize_section(
    entries: object, normalizer, default_key: str, default_factory
) -> dict:
    result = {}
    if isinstance(entries, dict):
        for raw_key, raw_entry in entries.items():
            key = str(raw_key).strip()
            if not key:
                continue
            result[key] = normalizer(key, raw_entry)
    if not result:
        result[default_key] = normalizer(default_key, default_factory())
    return result


def normalize_radios(entries: object) -> dict:
    """Normalize the radios section, ensuring at least one entry."""
    return _normalize_section(
        entries, normalize_radio_entry, "radio-1", default_radio_entry
    )


def normalize_rotators(entries: object) -> dict:
    """Normalize the rotators section, ensuring at least one entry."""
    return _normalize_section(
        entries, normalize_rotator_entry, "rotator-1", default_rotator_entry
    )


def normalize_clusters(entries: object) -> dict:
    """Normalize the clusters section, ensuring at least one entry."""
    return _normalize_section(
        entries, normalize_cluster_entry, "cluster-1", default_cluster_entry
    )


def normalize_preferences(data: dict) -> dict:
    """Normalize instance sections in place and return the preferences dict."""
    data[SECTION_RADIOS] = normalize_radios(data.get(SECTION_RADIOS))
    data[SECTION_ROTATORS] = normalize_rotators(data.get(SECTION_ROTATORS))
    data[SECTION_CLUSTERS] = normalize_clusters(data.get(SECTION_CLUSTERS))
    return data


def migrate_legacy_radio(data: dict) -> dict:
    """Build a radio entry from the legacy flat preference fields.

    Legacy compatibility: only needed until all existing installations have
    been migrated to the ``radios`` mapping. Remove with the legacy flat
    radio keys after that.
    """
    if data.get("useflrig") is True:
        cat = "flrig"
    elif data.get("userigctld") is True:
        cat = "rigctld"
    elif data.get("usetci") is True:
        cat = "tci"
    else:
        cat = "none"
    entry = {
        "name": "Radio 1",
        "cat": cat,
        "host": data.get("CAT_ip", "localhost"),
        "port": data.get("CAT_port", 4532),
        "poll_interval": data.get("CAT_polldelta", 500),
        "cw_type": data.get("cwtype", 0),
        "cw_host": data.get("cwip", "localhost"),
        "cw_port": data.get("cwport", 6789),
        "sound_output": data.get("sounddevice", "default"),
        "sound_input": "default",
    }
    return normalize_radio_entry("radio-1", entry)


def migrate_legacy_rotator(data: dict) -> dict:
    """Build a rotator entry from the legacy flat preference fields.

    Legacy compatibility: only needed until all existing installations have
    been migrated to the ``rotators`` mapping. Remove with the legacy flat
    rotator keys after that.
    """
    entry = {
        "name": "Rotator 1",
        "host": data.get("rotctld_address", "localhost"),
        "port": data.get("rotctld_port", 4533),
    }
    return normalize_rotator_entry("rotator-1", entry)


def migrate_legacy_cluster(data: dict) -> dict:
    """Build a cluster entry from the legacy flat preference fields.

    Legacy compatibility: only needed until all existing installations have
    been migrated to the ``clusters`` mapping. Remove with the legacy flat
    cluster keys after that.
    """
    entry = {
        "name": "Cluster 1",
        "host": data.get("cluster_server", "dxc.nc7j.com"),
        "port": data.get("cluster_port", 7373),
        "login": data.get("cluster_login", ""),
        "password": data.get("cluster_password", ""),
        "filter": data.get("cluster_filter", "Set DX Filter SpotterCont=NA"),
        "mode": data.get("cluster_mode", "OPEN"),
    }
    return normalize_cluster_entry("cluster-1", entry)


def unique_key(entries: dict, prefix: str = "entry") -> str:
    """Generate the next unused sequential key such as ``radio-1``."""
    index = 1
    while f"{prefix}-{index}" in entries:
        index += 1
    return f"{prefix}-{index}"


def get_entries(pref: dict, section: str) -> dict:
    """Return a configuration section mapping, or an empty mapping."""
    entries = pref.get(section) if isinstance(pref, dict) else None
    return entries if isinstance(entries, dict) else {}


def get_entry(pref: dict, section: str, key: str) -> dict | None:
    """Return one configuration entry by mapping key, or None."""
    entry = get_entries(pref, section).get(key)
    return entry if isinstance(entry, dict) else None


def get_radio(pref: dict, key: str) -> dict | None:
    """Return one radio entry by mapping key."""
    return get_entry(pref, SECTION_RADIOS, key)


def resolve_radio_key(pref: dict, current_key: str | None) -> str:
    """Return the current radio key if valid, otherwise the first radio key."""
    radios = get_entries(pref, SECTION_RADIOS)
    if not radios:
        return "radio-1"
    if current_key in radios:
        return str(current_key)
    return str(next(iter(radios)))


def radio_entry(pref: dict, key: str) -> dict:
    """Return one normalized radio entry, falling back to defaults."""
    entry = get_radio(pref, key)
    if entry is None:
        return default_radio_entry()
    return normalize_radio_entry(key, entry)


def radio_display_name(pref: dict, key: str) -> str:
    """Return the configured display name for a radio key."""
    entry = get_radio(pref, key) or {}
    name = str(entry.get("name", "") or "").strip()
    return name or key


def vfo_memory_key(pref: dict, radio_key: str | None, vfo_id: object) -> str:
    """Return the band-memory key for a VFO, scoped to its radio."""
    if vfo_id is None:
        return "vfoa"
    radios = get_entries(pref, SECTION_RADIOS)
    first_key = str(next(iter(radios), "radio-1"))
    if radio_key not in radios:
        radio_key = first_key
    vfo_key = f"vfo{str(vfo_id).lower()}"
    if radio_key == first_key:
        return "vfoa" if vfo_key == "vfoa" else vfo_key
    return f"{radio_key}:{vfo_key}"


def get_rotator(pref: dict, key: str) -> dict | None:
    """Return one rotator entry by mapping key."""
    return get_entry(pref, SECTION_ROTATORS, key)


def resolve_rotator_key(pref: dict, current_key: str | None) -> str:
    """Return the current rotator key if valid, otherwise the first key."""
    entries = get_entries(pref, SECTION_ROTATORS)
    if not entries:
        return "rotator-1"
    if current_key in entries:
        return str(current_key)
    return str(next(iter(entries)))


def rotator_entry(pref: dict, key: str) -> dict:
    """Return one normalized rotator entry, falling back to defaults."""
    entry = get_rotator(pref, key)
    if entry is None:
        return default_rotator_entry()
    return normalize_rotator_entry(key, entry)


def rotator_display_name(pref: dict, key: str) -> str:
    """Return the configured display name for a rotator key."""
    entry = get_rotator(pref, key) or {}
    name = str(entry.get("name", "") or "").strip()
    return name or key


def get_cluster(pref: dict, key: str) -> dict | None:
    """Return one cluster entry by mapping key."""
    return get_entry(pref, SECTION_CLUSTERS, key)


def resolve_cluster_key(pref: dict, current_key: str | None) -> str:
    """Return the current cluster key if valid, otherwise the first key."""
    entries = get_entries(pref, SECTION_CLUSTERS)
    if not entries:
        return "cluster-1"
    if current_key in entries:
        return str(current_key)
    return str(next(iter(entries)))


def cluster_entry(pref: dict, key: str) -> dict:
    """Return one normalized cluster entry, falling back to defaults."""
    entry = get_cluster(pref, key)
    if entry is None:
        return default_cluster_entry()
    return normalize_cluster_entry(key, entry)


def cluster_display_name(pref: dict, key: str) -> str:
    """Return the configured display name for a cluster key."""
    entry = get_cluster(pref, key) or {}
    name = str(entry.get("name", "") or "").strip()
    return name or key


class Preferences:
    _path: Path = fsutils.CONFIG_FILE
    _data: dict = {}  # noqa: RUF012
    _defaults: dict = {  # noqa: RUF012
        "useqrz": False,
        "lookupusername": "username",
        "lookuppassword": "password",
        "run_state": True,
        "run_to_sp_on_qsy": False,
        "command_buttons": False,
        "cw_macros": True,
        "bands_modes": True,
        "bands": ["160m", "80m", "40m", "20m", "15m", "10m"],
        "band_memory": {},
        "current_database": "ham.db",
        "contest": "",
        "multicast_group": "239.1.1.1",
        "multicast_port": 2239,
        "interface_ip": "0.0.0.0",
        "send_rtc_scores": False,
        "rtc_url": "",
        "rtc_user": "",
        "rtc_pass": "",
        "rtc_interval": 2,
        "send_n1mm_packets": False,
        "n1mm_station_name": "20M CW Tent",
        "n1mm_operator": "Bernie",
        "n1mm_radioport": "127.0.0.1:12060",
        "n1mm_contactport": "127.0.0.1:12060",
        "n1mm_lookupport": "127.0.0.1:12060",
        "n1mm_scoreport": "127.0.0.1:12060",
        "usehamdb": False,
        "usehamqth": False,
        "cloudlog": False,
        "cloudlogapi": "",
        "cloudlogurl": "",
        "useserver": False,
        "im_the_master": False,
        "cluster_font_size": 10,
        "spotlistwindow": False,
        "spotlist_spots_level": 0,
        "spotlist_sort": "frequency",
        "multiplierwindow": False,
        "multiplier_slot": 1,
        "dxccwindow": False,
        "zonewindow": False,
        "tracker_scroll_to": True,
        "tracker_all_mults": True,
        "tracker_show_spots": True,
        "logwindow": False,
        "bandmapwindow": False,
        "clusterwindow": False,
        "checkwindow": False,
        "vfowindow": False,
        "ratewindow": False,
        "statisticswindow": False,
        "darkmode": True,
        "language": "en_US",
        "export_dir": "",
        SECTION_RADIOS: {"radio-1": default_radio_entry()},
        SECTION_ROTATORS: {"rotator-1": default_rotator_entry()},
        SECTION_CLUSTERS: {"cluster-1": default_cluster_entry()},
    }

    @classmethod
    def load(cls) -> dict:
        """Read the prefs file, merge over defaults, populate _data.

        Pure stdlib + logger. Never touches Qt.
        Missing file -> write defaults, return them.
        Parse error  -> log critical, return defaults.
        Legacy flat radio/rotator/cluster keys are migrated into the
        ``radios``/``rotators``/``clusters`` mappings when those sections are
        not present in the file, then dropped so they are not written back.
        The ``migrate_legacy_*`` calls and section checks can be removed once
        all existing installations have been migrated.
        """
        if os.path.exists(cls._path):
            try:
                with open(cls._path, "rt", encoding="utf-8") as file_descriptor:
                    raw = loads(file_descriptor.read())
                if not isinstance(raw, dict):
                    raise ValueError("preferences root must be an object")
                data = deepcopy(cls._defaults)
                data.update(raw)
                if SECTION_RADIOS not in raw:
                    data[SECTION_RADIOS] = {"radio-1": migrate_legacy_radio(data)}
                if SECTION_ROTATORS not in raw:
                    data[SECTION_ROTATORS] = {"rotator-1": migrate_legacy_rotator(data)}
                if SECTION_CLUSTERS not in raw:
                    data[SECTION_CLUSTERS] = {"cluster-1": migrate_legacy_cluster(data)}
                for key in LEGACY_KEYS_TO_REMOVE:
                    data.pop(key, None)
                cls._data = normalize_preferences(data)
            except (JSONDecodeError, ValueError, TypeError) as exc:
                logger.critical("Error parsing %s: %s", cls._path, exc)
                cls._data = normalize_preferences(deepcopy(cls._defaults))
        else:
            logger.info("No preference file. Writing a new one to %s.", cls._path)
            cls._data = normalize_preferences(deepcopy(cls._defaults))
            cls.save()
        return cls._data

    @classmethod
    def data(cls) -> dict:
        """Live reference to the in-memory dict. Mutations are visible to all callers."""
        return cls._data

    @classmethod
    def save(cls) -> None:
        """Atomic write: tmp file then os.replace()."""
        path = Path(cls._path)
        tmp_path = path.with_suffix(path.suffix + ".tmp")
        try:
            with open(tmp_path, "wt", encoding="utf-8") as file_descriptor:
                file_descriptor.write(dumps(cls._data, indent=4))
            os.replace(tmp_path, path)
        except (OSError, TypeError, ValueError) as exc:
            logger.critical("writepreferences: %s", exc)
