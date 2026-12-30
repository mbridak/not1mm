"""Call-history hooks take the invoking entry explicitly."""

from __future__ import annotations

import ast
from types import SimpleNamespace

from not1mm.lib.contest import PLUGIN_PATH, load_contest

HISTORY_METHODS = {"populate_history_info_line", "check_call_history"}
ENTRY_ATTRS = {"callsign", "history_info", "fields"}


def test_every_history_hook_takes_entry_and_does_not_use_parent_proxies():
    for path in sorted(PLUGIN_PATH.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.FunctionDef) and node.name in HISTORY_METHODS):
                continue
            assert [arg.arg for arg in node.args.args] == [
                "self",
                "entry",
            ], (path.name, node.name)
            for attr in ast.walk(node):
                if not (isinstance(attr, ast.Attribute) and attr.attr in ENTRY_ATTRS):
                    continue
                receiver = attr.value
                is_parent = isinstance(receiver, ast.Name) and receiver.id == "parent"
                is_self_parent = (
                    isinstance(receiver, ast.Attribute)
                    and receiver.attr == "parent"
                    and isinstance(receiver.value, ast.Name)
                    and receiver.value.id == "self"
                )
                assert not (is_parent or is_self_parent), (
                    path.name,
                    node.name,
                    attr.attr,
                )


class TextEdit:
    def __init__(self, text=""):
        self._text = text

    def text(self):
        return self._text

    def setText(self, text):  # noqa: N802
        self._text = text


class Fields:
    def __init__(self):
        self.NameText = TextEdit()
        self.SectText = TextEdit()


def test_history_hooks_use_the_passed_entry_and_parent_database():
    calls = []

    class Database:
        def fetch_call_history(self, call):
            calls.append(call)
            return {
                "Call": call,
                "Name": "Dave",
                "State": "MN",
                "UserText": "note",
            }

    parent = SimpleNamespace(database=Database())
    contest = load_contest("naqp_cw", parent)
    entry = SimpleNamespace(
        callsign=TextEdit("W1AW"),
        history_info=TextEdit(),
        fields=Fields(),
    )

    contest.populate_history_info_line(entry)
    assert calls == ["W1AW"]
    assert entry.history_info.text() == "W1AW, Dave, MN, note"

    contest.check_call_history(entry)
    assert calls == ["W1AW", "W1AW"]
    assert entry.history_info.text() == "note"
    assert entry.fields.NameText.text() == "Dave"
    assert entry.fields.SectText.text() == "MN"
