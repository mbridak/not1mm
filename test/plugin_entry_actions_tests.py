"""Entry setup, ESM and reset hooks use the explicit entry argument."""

from __future__ import annotations

import ast
from pathlib import Path

from contest_harness import ENTRY_PROXY_NAMES
from not1mm.lib.contest import PLUGIN_PATH

ENTRY_METHODS = {
    "init_contest",
    "interface",
    "visible_fields",
    "set_tab_next",
    "reset_label",
    "process_esm",
    "esm_exchange_ready",
    "esm_exchange_edits",
    "_resend_corrected_call",
    "_send_macros_through_fldigi",
}


def _sources():
    yield from sorted(PLUGIN_PATH.glob("*.py"))
    yield PLUGIN_PATH.parent / "lib" / "contest.py"


def test_every_entry_action_hook_takes_entry_and_avoids_parent_proxies():
    seen = set()
    for path in _sources():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.FunctionDef) and node.name in ENTRY_METHODS):
                continue
            args = [arg.arg for arg in node.args.args]
            assert args[:2] == ["self", "entry"], (path.name, node.name, args)
            seen.add(node.name)
            for attr in ast.walk(node):
                if not (
                    isinstance(attr, ast.Attribute) and attr.attr in ENTRY_PROXY_NAMES
                ):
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
    assert ENTRY_METHODS <= seen
