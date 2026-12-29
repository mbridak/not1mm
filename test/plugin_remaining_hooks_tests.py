"""Remaining plugin exchange/dupe helpers take the explicit entry."""

from __future__ import annotations

import ast
from types import SimpleNamespace

from contest_harness import ENTRY_PROXY_NAMES, entry_proxy_references
from not1mm.lib.contest import PLUGIN_PATH, load_contest


def _no_parent_proxies(node):
    for attr in ast.walk(node):
        if not isinstance(attr, ast.Attribute) or attr.attr not in ENTRY_PROXY_NAMES:
            continue
        receiver = attr.value
        is_parent = isinstance(receiver, ast.Name) and receiver.id == "parent"
        is_self_parent = (
            isinstance(receiver, ast.Attribute)
            and receiver.attr == "parent"
            and isinstance(receiver.value, ast.Name)
            and receiver.value.id == "self"
        )
        if is_parent or is_self_parent:
            return attr.attr
    return None


def test_no_plugin_uses_entry_owned_parent_proxies():
    assert entry_proxy_references() == {}


def test_parse_exchange_helpers_take_entry_and_avoid_parent_proxies():
    seen = set()
    for path in sorted(PLUGIN_PATH.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (
                isinstance(node, ast.FunctionDef)
                and node.name == "parse_exchange"
                and node.args.args
                and node.args.args[0].arg == "self"
            ):
                continue
            args = [arg.arg for arg in node.args.args]
            assert args == ["self", "entry"], (path.name, args)
            assert _no_parent_proxies(node) is None, (path.name, node.name)
            seen.add(path.name)
    assert seen


def test_dupe_hooks_accept_optional_entry_and_avoid_parent_proxies():
    for path in sorted(PLUGIN_PATH.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (
                isinstance(node, ast.FunctionDef)
                and node.name == "specific_contest_check_dupe"
            ):
                continue
            args = node.args.args
            assert [arg.arg for arg in args] == [
                "self",
                "call",
                "contact",
                "entry",
            ], path.name
            assert ast.unparse(node.args.defaults[-1]) == "None", path.name
            assert _no_parent_proxies(node) is None, (path.name, node.name)


class TextEdit:
    def __init__(self, text=""):
        self._text = text

    def text(self):
        return self._text

    def setText(self, text):  # noqa: N802
        self._text = text


def test_parse_exchange_reads_and_labels_the_passed_entry():
    contest = load_contest("darc_vhf", SimpleNamespace())
    entry = SimpleNamespace(
        fields=SimpleNamespace(RcvNrText=TextEdit("001 JO89AB")),
        exch_label=TextEdit(),
    )

    assert contest.parse_exchange(entry) == ("001", "JO89AB")
    assert entry.exch_label.text() == "Sn:001 Grid:JO89AB"


def test_specific_dupe_hook_falls_back_to_the_passed_entry_contact():
    contest = load_contest(
        "rsgb_80m_cc",
        SimpleNamespace(
            database=SimpleNamespace(fetch_all_contacts_asc=lambda: []),
            radio_state={"mode": "CW"},
            pref={"contest": "1"},
        ),
    )
    entry = SimpleNamespace(contact={"Call": "G4ABC", "Mode": "CW"})

    assert contest.specific_contest_check_dupe("G4ABC", entry=entry) == {
        "isdupe": False
    }


def test_is_dupe_forwards_entry_into_period_dupe_check():
    calls = []

    class Database:
        def check_dupe_on_period_mode(self, call, band, mode, period):
            calls.append((call, band, mode, period))
            return {"isdupe": True}

    contest = load_contest(
        "es_field_day",
        SimpleNamespace(database=Database(), radio_state={"mode": "CW"}),
    )
    entry = SimpleNamespace(
        contact={"Band": 14.0, "Mode": "CW", "TS": "2026-12-12 14:22:00"}
    )

    assert contest.is_dupe("DL1ABC", 14.0, "CW", entry=entry) is True
    assert calls == [("DL1ABC", 14.0, "CW", "2026-12-12 14:00")]
