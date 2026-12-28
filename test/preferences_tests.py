"""Multi-radio/rotator/cluster preferences schema, migration and helpers."""

import json

import pytest

from not1mm.lib.preferences import (
    LEGACY_KEYS_TO_REMOVE,
    Preferences,
    default_cluster_entry,
    default_radio_entry,
    default_rotator_entry,
    get_cluster,
    get_entries,
    get_entry,
    get_radio,
    get_rotator,
    normalize_preferences,
    cluster_display_name,
    cluster_entry,
    radio_display_name,
    radio_entry,
    resolve_cluster_key,
    resolve_radio_key,
    resolve_rotator_key,
    rotator_display_name,
    rotator_entry,
    unique_key,
    vfo_memory_key,
)


@pytest.fixture
def config_path(tmp_path, monkeypatch):
    path = tmp_path / "not1mm.json"
    monkeypatch.setattr(Preferences, "_path", path)
    monkeypatch.setattr(Preferences, "_data", {})
    return path


def write_config(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def test_missing_config_writes_default_instance_mappings(config_path):
    data = Preferences.load()

    assert list(data["radios"]) == ["radio-1"]
    assert list(data["rotators"]) == ["rotator-1"]
    assert list(data["clusters"]) == ["cluster-1"]
    assert data["radios"]["radio-1"]["name"] == "Radio 1"
    assert data["radios"]["radio-1"]["cat"] == "none"
    assert data["rotators"]["rotator-1"]["port"] == 4533
    assert data["clusters"]["cluster-1"]["mode"] == "OPEN"
    saved = json.loads(config_path.read_text(encoding="utf-8"))
    assert saved["radios"]["radio-1"]["sound_output"] == "default"
    assert not any(key in data for key in LEGACY_KEYS_TO_REMOVE)
    assert not any(key in saved for key in LEGACY_KEYS_TO_REMOVE)
    assert not any(key in Preferences._defaults for key in LEGACY_KEYS_TO_REMOVE)


def test_load_deep_copies_nested_defaults(config_path):
    data = Preferences.load()
    data["radios"]["radio-1"]["name"] = "Changed"
    data["radios"]["radio-1"]["cw_type"] = "cat"

    assert Preferences._defaults["radios"]["radio-1"]["name"] == "Radio 1"
    assert Preferences._defaults["radios"]["radio-1"]["cw_type"] == "none"


def test_legacy_flat_preferences_migrate_to_mapping_entries(config_path):
    write_config(
        config_path,
        {
            "CAT_ip": "10.0.0.5",
            "CAT_port": "4540",
            "CAT_polldelta": "750",
            "useflrig": True,
            "userigctld": True,
            "cwtype": 2,
            "cwip": "cw.local",
            "cwport": "8000",
            "sounddevice": "USB Audio",
            "rotctld_address": "rotator.local",
            "rotctld_port": "4534",
            "cluster_server": "cluster.local",
            "cluster_port": "7000",
            "cluster_login": "N0CALL",
            "cluster_password": "secret",
            "cluster_filter": "filter me",
            "cluster_mode": "filter",
        },
    )

    data = Preferences.load()
    assert not any(key in data for key in LEGACY_KEYS_TO_REMOVE)

    Preferences.save()
    saved = json.loads(config_path.read_text(encoding="utf-8"))
    assert not any(key in saved for key in LEGACY_KEYS_TO_REMOVE)

    radio = data["radios"]["radio-1"]
    assert radio["name"] == "Radio 1"
    assert radio["cat"] == "flrig"
    assert radio["host"] == "10.0.0.5"
    assert radio["port"] == 4540
    assert radio["poll_interval"] == 750
    assert radio["cw_type"] == "winkeyer"
    assert radio["cw_host"] == "cw.local"
    assert radio["cw_port"] == 8000
    assert radio["sound_output"] == "USB Audio"
    assert radio["sound_input"] == "default"

    rotator = data["rotators"]["rotator-1"]
    assert rotator == {
        "name": "Rotator 1",
        "host": "rotator.local",
        "port": 4534,
    }

    cluster = data["clusters"]["cluster-1"]
    assert cluster["host"] == "cluster.local"
    assert cluster["port"] == 7000
    assert cluster["login"] == "N0CALL"
    assert cluster["password"] == "secret"
    assert cluster["filter"] == "filter me"
    assert cluster["mode"] == "FILTER"


def test_legacy_cat_method_precedence_matches_runtime(config_path):
    write_config(config_path, {"userigctld": True, "usetci": True})
    assert Preferences.load()["radios"]["radio-1"]["cat"] == "rigctld"

    write_config(config_path, {"usetci": True})
    data = Preferences.load()
    assert data["radios"]["radio-1"]["cat"] == "tci"
    assert not any(key in data for key in LEGACY_KEYS_TO_REMOVE)


def test_legacy_keys_are_dropped_even_when_the_mappings_exist(config_path):
    write_config(
        config_path,
        {
            "radios": {"radio-1": default_radio_entry("Main")},
            "CAT_ip": "10.0.0.5",
            "cluster_server": "cluster.local",
        },
    )
    data = Preferences.load()
    assert data["radios"]["radio-1"]["name"] == "Main"
    assert "CAT_ip" not in data
    assert "cluster_server" not in data


def test_existing_mapping_is_normalized_and_key_survives_rename(config_path):
    write_config(
        config_path,
        {
            "radios": {
                "ic7610": {
                    "name": "IC-7610",
                    "cat": "fake",
                    "port": "bad",
                    "cw_type": 3,
                    "poll_interval": "",
                }
            },
            "rotators": {},
            "clusters": [],
        },
    )

    data = Preferences.load()
    assert list(data["radios"]) == ["ic7610"]
    radio = data["radios"]["ic7610"]
    assert radio["name"] == "IC-7610"
    assert radio["cat"] == "none"
    assert radio["port"] == 4532
    assert radio["cw_type"] == "cat"
    assert radio["poll_interval"] == 500
    assert radio["sound_input"] == "default"
    assert data["rotators"]["rotator-1"]["name"] == "Rotator 1"
    assert data["clusters"]["cluster-1"]["name"] == "Cluster 1"

    write_config(
        config_path,
        {"radios": {"ic7610": {"name": "Main Rig", "cat": "tci", "port": 50001}}},
    )
    data = Preferences.load()
    assert list(data["radios"]) == ["ic7610"]
    assert data["radios"]["ic7610"]["name"] == "Main Rig"


def test_normalization_recovers_from_bad_entry_shapes():
    data = normalize_preferences(
        {
            "radios": {"bad": "not a dict", "": {"name": "Ignored"}},
            "rotators": "not a mapping",
            "clusters": {"nc7j": {"name": "", "mode": "filter", "filter": ""}},
        }
    )
    assert data["radios"]["bad"]["name"] == "bad"
    assert data["radios"]["bad"]["cat"] == "none"
    assert "" not in data["radios"]
    assert data["rotators"] == {"rotator-1": default_rotator_entry()}
    assert data["clusters"]["nc7j"]["name"] == "nc7j"
    assert data["clusters"]["nc7j"]["mode"] == "FILTER"
    assert data["clusters"]["nc7j"]["filter"] == ""


def test_key_generation_helpers():
    assert unique_key({}, "radio") == "radio-1"
    assert unique_key({"radio-1": {}}, "radio") == "radio-2"
    assert unique_key({"radio-1": {}, "radio-2": {}}, "radio") == "radio-3"
    assert unique_key({"radio-2": {}}, "radio") == "radio-1"
    assert unique_key({}, "rotator") == "rotator-1"
    assert unique_key({"cluster-1": {}}, "cluster") == "cluster-2"


def test_lookup_helpers():
    data = {
        "radios": {"ic7610": default_radio_entry("IC-7610")},
        "rotators": {},
        "clusters": {"nc7j": {"name": "NC7J"}},
    }
    assert get_entries(data, "radios") == data["radios"]
    assert get_entries(data, "rotators") == {}
    assert get_entries(data, "missing") == {}
    assert get_entry(data, "clusters", "nc7j") == {"name": "NC7J"}
    assert get_entry(data, "clusters", "missing") is None
    assert get_radio(data, "ic7610")["name"] == "IC-7610"
    assert get_rotator(data, "rotator-1") is None
    assert get_cluster(data, "nc7j") == {"name": "NC7J"}
    assert get_entries(None, "radios") == {}


def test_save_and_reload_round_trip(config_path):
    data = Preferences.load()
    data["radios"]["radio-1"]["name"] = "IC-7610"
    data["radios"]["radio-1"]["port"] = 4540
    data["rotators"]["tower"] = default_rotator_entry("Tower")
    data["clusters"]["nc7j"] = default_cluster_entry("NC7J")
    Preferences.save()

    reloaded = Preferences.load()
    assert reloaded["radios"]["radio-1"]["name"] == "IC-7610"
    assert reloaded["radios"]["radio-1"]["port"] == 4540
    assert reloaded["rotators"]["tower"]["name"] == "Tower"
    assert reloaded["clusters"]["nc7j"]["name"] == "NC7J"


def test_corrupt_config_falls_back_to_fresh_defaults(config_path):
    config_path.write_text("[not json", encoding="utf-8")
    data = Preferences.load()
    assert data["radios"]["radio-1"] == default_radio_entry()
    data["radios"]["radio-1"]["name"] = "Changed"
    assert Preferences._defaults["radios"]["radio-1"]["name"] == "Radio 1"


def test_active_radio_helpers():
    data = {
        "radios": {
            "ic7610": default_radio_entry("IC-7610"),
            "backup": {**default_radio_entry(""), "port": "bad"},
        }
    }
    assert resolve_radio_key(data, None) == "ic7610"
    assert resolve_radio_key(data, "ic7610") == "ic7610"
    assert resolve_radio_key(data, "missing") == "ic7610"
    assert resolve_radio_key({}, None) == "radio-1"
    assert radio_display_name(data, "ic7610") == "IC-7610"
    assert radio_display_name(data, "backup") == "backup"
    assert radio_entry(data, "ic7610")["name"] == "IC-7610"
    normalized = radio_entry(data, "backup")
    assert normalized["port"] == 4532
    assert radio_entry({}, "radio-1")["name"] == "Radio 1"


def test_vfo_memory_key_helper_is_radio_scoped():
    data = {
        "radios": {
            "radio-1": default_radio_entry("Main"),
            "radio-2": default_radio_entry("Backup"),
        }
    }
    assert vfo_memory_key(data, "radio-1", None) == "vfoa"
    assert vfo_memory_key(data, "radio-1", "A") == "vfoa"
    assert vfo_memory_key(data, "radio-1", "B") == "vfob"
    assert vfo_memory_key(data, "radio-2", "MAIN") == "radio-2:vfomain"
    assert vfo_memory_key(data, "missing", "A") == "vfoa"
    assert vfo_memory_key({}, "radio-1", "B") == "vfob"


def test_rotator_helpers():
    data = {
        "rotators": {
            "tower": default_rotator_entry("Tower"),
            "backup": {**default_rotator_entry(""), "port": "bad"},
        }
    }
    assert resolve_rotator_key(data, None) == "tower"
    assert resolve_rotator_key(data, "backup") == "backup"
    assert resolve_rotator_key(data, "missing") == "tower"
    assert resolve_rotator_key({}, None) == "rotator-1"
    assert rotator_display_name(data, "tower") == "Tower"
    assert rotator_display_name(data, "backup") == "backup"
    assert rotator_entry(data, "tower")["name"] == "Tower"
    assert rotator_entry(data, "backup")["port"] == 4533
    assert rotator_entry({}, "rotator-1")["name"] == "Rotator 1"


def test_cluster_helpers():
    data = {
        "clusters": {
            "nc7j": default_cluster_entry("NC7J"),
            "local": {**default_cluster_entry(""), "port": "bad"},
        }
    }
    assert resolve_cluster_key(data, None) == "nc7j"
    assert resolve_cluster_key(data, "local") == "local"
    assert resolve_cluster_key(data, "missing") == "nc7j"
    assert resolve_cluster_key({}, None) == "cluster-1"
    assert cluster_display_name(data, "nc7j") == "NC7J"
    assert cluster_display_name(data, "local") == "local"
    assert cluster_entry(data, "nc7j")["name"] == "NC7J"
    assert cluster_entry(data, "local")["port"] == 7373
    assert cluster_entry({}, "cluster-1")["name"] == "Cluster 1"
