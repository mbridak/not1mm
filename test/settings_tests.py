"""Dynamic multi-radio/rotator/cluster settings dialog behavior."""

import json

import pytest
from PyQt6 import QtCore, QtWidgets

from not1mm import fsutils
from not1mm.lib import settings as settings_module
from not1mm.lib.edit_station import EditStation
from not1mm.lib.preferences import (
    LEGACY_KEYS_TO_REMOVE,
    Preferences,
    default_cluster_entry,
    default_rotator_entry,
)
from not1mm.lib.settings import RadioSettingsPage, Settings


@pytest.fixture(scope="module")
def app():
    instance = QtWidgets.QApplication.instance()
    return instance or QtWidgets.QApplication([])


@pytest.fixture
def pref(tmp_path, monkeypatch):
    path = tmp_path / "not1mm.json"
    monkeypatch.setattr(Preferences, "_path", path)
    monkeypatch.setattr(Preferences, "_data", {})
    monkeypatch.setattr(settings_module, "sd", None)
    return Preferences.load()


def test_settings_dialog_stays_on_top(app, pref):
    dialog = Settings(fsutils.APP_DATA_PATH, pref)
    try:
        assert dialog.windowFlags() & QtCore.Qt.WindowType.WindowStaysOnTopHint
    finally:
        dialog.close()


def test_station_settings_dialog_stays_on_top(app):
    dialog = EditStation(fsutils.APP_DATA_PATH)
    try:
        assert dialog.windowFlags() & QtCore.Qt.WindowType.WindowStaysOnTopHint
    finally:
        dialog.close()


def test_default_settings_has_one_page_per_type_with_remove_disabled(app, pref):
    dialog = Settings(fsutils.APP_DATA_PATH, pref)
    assert [page.key for page in dialog.radio_pages] == ["radio-1"]
    assert [page.display_name() for page in dialog.radio_pages] == ["Radio 1"]
    assert [page.key for page in dialog.rotator_pages] == ["rotator-1"]
    assert [page.key for page in dialog.cluster_pages] == ["cluster-1"]
    assert not dialog.radio_pages[0].remove_button.isEnabled()
    assert not dialog.rotator_pages[0].remove_button.isEnabled()
    assert not dialog.cluster_pages[0].remove_button.isEnabled()


def test_add_and_remove_instances_keeps_last_entry(app, pref):
    dialog = Settings(fsutils.APP_DATA_PATH, pref)

    dialog.add_radio_button.click()
    assert [page.display_name() for page in dialog.radio_pages] == [
        "Radio 1",
        "Radio 2",
    ]
    assert [page.key for page in dialog.radio_pages] == ["radio-1", "radio-2"]
    assert all(page.remove_button.isEnabled() for page in dialog.radio_pages)

    dialog.radio_pages[1].remove_button.click()
    assert [page.key for page in dialog.radio_pages] == ["radio-1"]
    assert not dialog.radio_pages[0].remove_button.isEnabled()
    dialog._remove_radio_page(dialog.radio_pages[0])
    assert len(dialog.radio_pages) == 1

    dialog.add_rotator_button.click()
    assert [page.display_name() for page in dialog.rotator_pages] == [
        "Rotator 1",
        "Rotator 2",
    ]
    dialog.rotator_pages[0].remove_button.click()
    assert [page.key for page in dialog.rotator_pages] == ["rotator-2"]

    dialog.add_cluster_button.click()
    assert [page.display_name() for page in dialog.cluster_pages] == [
        "Cluster 1",
        "Cluster 2",
    ]
    dialog.cluster_pages[0].remove_button.click()
    assert [page.key for page in dialog.cluster_pages] == ["cluster-2"]
    assert not dialog.cluster_pages[0].remove_button.isEnabled()


def test_rename_keeps_stable_keys_and_saves_mappings(app, pref):
    pref["radios"] = {
        "ic7610": {
            "name": "IC-7610",
            "cat": "rigctld",
            "host": "10.0.0.2",
            "port": "4540",
            "poll_interval": "750",
            "cw_type": "winkeyer",
            "cw_host": "cw.local",
            "cw_port": "8000",
            "sound_output": "USB Audio",
            "sound_input": "USB Mic",
        }
    }
    pref["rotators"] = {"tower": default_rotator_entry("Tower")}
    pref["clusters"] = {"nc7j": default_cluster_entry("NC7J")}
    dialog = Settings(fsutils.APP_DATA_PATH, pref)

    radio = dialog.radio_pages[0]
    assert radio.key == "ic7610"
    assert radio.display_name() == "IC-7610"
    assert radio.userigctld_radioButton.isChecked()
    assert radio.usepywinkeyer_radioButton.isChecked()
    assert radio.rigcontrolport_field.text() == "4540"
    assert radio.sounddevice_tx.currentText() == "USB Audio"

    radio.name_edit.setText("Main Rig")
    dialog.rotator_pages[0].name_edit.setText("Main Tower")
    dialog.cluster_pages[0].name_edit.setText("Local Cluster")
    assert dialog.save_changes() is True

    assert list(pref["radios"]) == ["ic7610"]
    assert pref["radios"]["ic7610"]["name"] == "Main Rig"
    assert pref["radios"]["ic7610"]["port"] == 4540
    assert pref["radios"]["ic7610"]["poll_interval"] == 750
    assert pref["radios"]["ic7610"]["cw_type"] == "winkeyer"
    assert pref["radios"]["ic7610"]["sound_output"] == "USB Audio"
    assert pref["radios"]["ic7610"]["sound_input"] == "USB Mic"
    assert list(pref["rotators"]) == ["tower"]
    assert pref["rotators"]["tower"]["name"] == "Main Tower"
    assert list(pref["clusters"]) == ["nc7j"]
    assert pref["clusters"]["nc7j"]["name"] == "Local Cluster"


def test_save_collects_fields_without_legacy_keys(app, pref):
    dialog = Settings(fsutils.APP_DATA_PATH, pref)
    radio = dialog.radio_pages[0]
    radio.name_edit.setText("IC-7610")
    radio.usetci_radioButton.setChecked(True)
    radio.rigcontrolip_field.setText("192.168.1.20")
    radio.rigcontrolport_field.setText("50001")
    radio.catpoll_field.setValue(600)
    radio.usecwdaemon_radioButton.setChecked(True)
    radio.cwip_field.setText("192.168.1.21")
    radio.cwport_field.setText("7000")
    radio.sounddevice_tx.addItem("USB Audio")
    radio.sounddevice_tx.setCurrentText("USB Audio")
    radio.sounddevice_rx.addItem("USB Mic")
    radio.sounddevice_rx.setCurrentText("USB Mic")

    rotator = dialog.rotator_pages[0]
    rotator.name_edit.setText("Tower")
    rotator.rotctld_address_2.setText("rot.local")
    rotator.rotctld_port_2.setText("4534")

    cluster = dialog.cluster_pages[0]
    cluster.name_edit.setText("NC7J")
    cluster.cluster_server_field.setText("cluster.local")
    cluster.cluster_port_field.setText("7000")
    cluster.cluster_login_field.setText("N0CALL")
    cluster.cluster_password_field.setText("secret")
    cluster.cluster_filter.setText("filter")
    cluster.cluster_mode.setCurrentText("FILTER")

    assert dialog.save_changes() is True
    saved_radio = pref["radios"]["radio-1"]
    assert saved_radio["cat"] == "tci"
    assert saved_radio["host"] == "192.168.1.20"
    assert saved_radio["port"] == 50001
    assert saved_radio["poll_interval"] == 600
    assert saved_radio["cw_type"] == "cwdaemon"
    assert saved_radio["cw_host"] == "192.168.1.21"
    assert saved_radio["cw_port"] == 7000
    assert saved_radio["sound_output"] == "USB Audio"
    assert saved_radio["sound_input"] == "USB Mic"

    assert pref["rotators"]["rotator-1"]["name"] == "Tower"
    assert pref["rotators"]["rotator-1"]["host"] == "rot.local"
    assert pref["rotators"]["rotator-1"]["port"] == 4534
    assert pref["clusters"]["cluster-1"]["name"] == "NC7J"
    assert pref["clusters"]["cluster-1"]["host"] == "cluster.local"
    assert pref["clusters"]["cluster-1"]["port"] == 7000
    assert pref["clusters"]["cluster-1"]["login"] == "N0CALL"
    assert pref["clusters"]["cluster-1"]["password"] == "secret"
    assert pref["clusters"]["cluster-1"]["filter"] == "filter"
    assert pref["clusters"]["cluster-1"]["mode"] == "FILTER"

    saved = json.loads(Preferences._path.read_text(encoding="utf-8"))
    for key in LEGACY_KEYS_TO_REMOVE:
        assert key not in pref, key
        assert key not in saved, key


def test_invalid_names_block_save_and_warn(app, pref, monkeypatch):
    warnings = []
    monkeypatch.setattr(
        QtWidgets.QMessageBox,
        "warning",
        lambda *args: warnings.append(args[2]),
    )
    dialog = Settings(fsutils.APP_DATA_PATH, pref)
    dialog.add_radio_button.click()
    dialog.radio_pages[1].name_edit.setText("radio 1")

    assert dialog.save_changes() is False
    assert warnings == ["Radio names must be unique: 'radio 1'."]
    assert list(pref["radios"]) == ["radio-1"]

    dialog.radio_pages[1].name_edit.setText("   ")
    assert dialog.save_changes() is False
    assert warnings[-1] == "Radio names must not be empty."

    dialog.radio_pages[1].name_edit.setText("Backup")
    assert dialog.save_changes() is True
    assert pref["radios"]["radio-2"]["name"] == "Backup"


def test_accept_only_closes_when_validation_succeeds(app, pref, monkeypatch):
    warnings = []
    monkeypatch.setattr(
        QtWidgets.QMessageBox,
        "warning",
        lambda *args: warnings.append(args[2]),
    )
    dialog = Settings(fsutils.APP_DATA_PATH, pref)
    dialog.add_radio_button.click()
    dialog.radio_pages[1].name_edit.setText("Radio 1")
    dialog._on_accept()
    assert dialog.result() == 0
    assert warnings

    dialog.radio_pages[1].name_edit.setText("Backup")
    dialog._on_accept()
    assert dialog.result() == QtWidgets.QDialog.DialogCode.Accepted
    assert pref["radios"]["radio-2"]["name"] == "Backup"


def test_edits_do_not_touch_preferences_until_save(app, pref):
    dialog = Settings(fsutils.APP_DATA_PATH, pref)
    dialog.add_radio_button.click()
    dialog.radio_pages[0].name_edit.setText("Renamed")
    assert len(pref["radios"]) == 1
    assert pref["radios"]["radio-1"]["name"] == "Radio 1"


def test_radio_page_fields_and_cw_hints(app):
    page = RadioSettingsPage(["Speakers"], ["Microphone"])
    page.load(
        "ic7610",
        {
            "name": "IC-7610",
            "cat": "flrig",
            "port": 12345,
            "cw_type": "cat",
            "sound_output": "Speakers",
            "sound_input": "Microphone",
        },
    )
    assert page.useflrig_radioButton.isChecked()
    assert not page.cwip_field.isEnabled()
    assert page.sounddevice_tx.currentText() == "Speakers"
    assert page.sounddevice_rx.currentText() == "Microphone"
    assert page.sounddevice_tx.findText("default") != -1

    page.usepywinkeyer_radioButton.setChecked(True)
    assert page.cwip_field.isEnabled()
    assert page.cwport_field.placeholderText() == "8000"
    data = page.to_dict()
    assert data["cat"] == "flrig"
    assert data["port"] == 12345
    assert data["cw_type"] == "winkeyer"

    page.usecwnone_radioButton.setChecked(True)
    assert not page.cwip_field.isEnabled()
    assert page.to_dict()["cw_type"] == "none"
