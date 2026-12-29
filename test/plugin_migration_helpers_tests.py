"""Helpers for migrating contest plugins to the explicit entry argument."""

from types import SimpleNamespace

from contest_harness import (
    ENTRY_PROXY_NAMES,
    EntryFacade,
    count_entry_proxy_references,
    entry_proxy_references,
)


def test_entry_facade_shares_the_fake_host_state():
    host = SimpleNamespace(
        fields=object(),
        contact={"Call": "W1AW"},
        history_info=object(),
    )
    facade = EntryFacade(host)

    assert facade.fields is host.fields
    assert facade.contact is host.contact
    assert facade.history_info is host.history_info

    contact = {"Call": "K1ABC"}
    facade.contact = contact
    assert host.contact is contact


def test_entry_proxy_scan_counts_only_entry_owned_parent_names():
    source = """
def hook():
    parent = self.parent
    call = parent.callsign.text()
    parent.fields.SNTText.text()
    self.parent.history_info.setText("")
    parent.database.fetch_call_exists(call)
    parent.contest_settings.get("SentExchange")
    parent.make_button_green(parent.F1)
    self.parent.RoverLocation = "FN42"
    parent.system_message.setText("ready")
"""
    counts = count_entry_proxy_references(source)

    assert counts == {
        "F1": 1,
        "callsign": 1,
        "fields": 1,
        "history_info": 1,
        "make_button_green": 1,
    }
    assert set(counts) <= ENTRY_PROXY_NAMES


def test_entry_proxy_scan_reads_a_plugin_directory(tmp_path):
    (tmp_path / "__init__.py").write_text("parent.fields", encoding="utf-8")
    (tmp_path / "alpha.py").write_text(
        "def hook(self):\n    return self.parent.callsign\n", encoding="utf-8"
    )
    (tmp_path / "beta.py").write_text(
        "def points(self):\n    return self.parent.database\n", encoding="utf-8"
    )

    assert entry_proxy_references(tmp_path) == {"alpha": {"callsign": 1}}


def test_every_entry_owned_name_is_covered_by_the_audit():
    expected = {
        "fields",
        "callsign",
        "contact",
        "history_info",
        "esm_dict",
        "esm_call_sent",
        "make_button_green",
        "make_button_blue",
        "restore_button_color",
        "next_field",
        "tab_next",
        "save_contact",
        "set_running",
        "process_function_key",
        "process_macro",
        "F1",
        "F12",
        "radioButton_run",
        "history_info",
    }
    assert expected <= ENTRY_PROXY_NAMES
    # Globals stay on the application-services parent.
    assert not (
        {"database", "station", "contest_settings", "radio_state", "pref"}
        & ENTRY_PROXY_NAMES
    )
