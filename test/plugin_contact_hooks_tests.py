"""Contact-field, prefill and logging hooks take the invoking entry."""

from __future__ import annotations

import ast
from types import SimpleNamespace

from contest_harness import ENTRY_PROXY_NAMES
from not1mm.lib import contact_info
from not1mm.lib.contest import PLUGIN_PATH, load_contest

CONTACT_METHODS = {
    "set_contact_vars",
    "prefill_contact",
    "before_log_contact",
    "after_log_contact",
    "prepare_contact",
    "validate",
    "my_sent_exchange",
}


def _parent_proxy_attrs(node):
    """Entry-owned attributes still read or written through parent."""
    found = []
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
            found.append(attr.attr)
    return found


def test_contact_hooks_take_explicit_entry_and_use_it():
    for path in sorted(PLUGIN_PATH.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not (isinstance(node, ast.FunctionDef) and node.name in CONTACT_METHODS):
                continue
            args = [arg.arg for arg in node.args.args]
            if node.name == "set_contact_vars":
                assert args == ["self", "contact", "entry"], path.name
            elif node.name == "prefill_contact":
                assert args == [
                    "self",
                    "call",
                    "band",
                    "mode",
                    "fields",
                    "entry",
                ], path.name
                assert ast.unparse(node.args.defaults[-1]) == "None", path.name
            elif node.name == "validate":
                if args != ["self"]:
                    assert args == ["self", "entry"], path.name
            elif node.name in (
                "before_log_contact",
                "after_log_contact",
                "prepare_contact",
            ):
                assert args == ["self", "contact", "entry"], path.name
            elif node.name == "my_sent_exchange":
                assert args == ["self", "entry"], path.name
            assert not _parent_proxy_attrs(node), (path.name, node.name)


class TextEdit:
    def __init__(self, text=""):
        self._text = text

    def text(self):
        return self._text

    def setText(self, text):  # noqa: N802
        self._text = text


def test_set_contact_vars_reads_fields_and_serial_from_entry():
    contest = load_contest(
        "ssa_mt_cw", SimpleNamespace(contest_settings={"SentExchange": "JO89"})
    )
    entry = SimpleNamespace(
        current_sn="007",
        fields=SimpleNamespace(
            SNTText=TextEdit("599"),
            RCVText=TextEdit("599"),
            SntNrText=TextEdit("007"),
            RcvNrText=TextEdit("123"),
            Exchange1Text=TextEdit("JP75XX"),
        ),
    )
    contact = {}

    contest.set_contact_vars(contact, entry)

    assert contact == {
        "SNT": "599",
        "RCV": "599",
        "SentNr": "007",
        "GridSquare": "JO89",
        "NR": "123",
        "Exchange1": "JP75XX",
    }


def test_after_log_contact_advances_the_entry_serial():
    contest = load_contest("ta_vhf_uhf_contest", SimpleNamespace())
    entry = SimpleNamespace(
        current_sn="005",
        fields=SimpleNamespace(SntNrText=TextEdit("005")),
    )

    contest.after_log_contact({}, entry)

    assert entry.fields.SntNrText.text() == "006"


def test_before_log_contact_validates_the_entry_fields():
    messages = []
    contest = load_contest(
        "10_10_fall_cw", SimpleNamespace(show_message_box=messages.append)
    )
    entry = SimpleNamespace(
        fields=SimpleNamespace(Exchange1Text=TextEdit("Dave 1234 NC"))
    )

    contest.before_log_contact({}, entry)
    assert messages == []

    entry.fields.Exchange1Text.setText("bad")
    contest.before_log_contact({}, entry)
    assert messages == ["The exchange was invalid."]


def test_base_prefill_uses_the_entry_macro_and_serial():
    def parent_macro(*_args, **_kwargs):
        raise AssertionError("parent.process_macro must not be used")

    contest = load_contest(
        "ok1wc",
        SimpleNamespace(
            contest_settings={"SentExchange": "#"},
            process_macro=parent_macro,
        ),
    )
    entry = SimpleNamespace(
        current_sn="7",
        process_macro=lambda macro, cut=True: f"macro({macro},{cut})",
    )

    assert contest.prefill_contact("K5ABC", 14.0, "CW", {}, entry=entry) == {
        "SentNr": "macro(#,False)"
    }
    assert contest.sent_serial(entry) == "007"
    assert contest.sent_serial(None) == "001"


def test_prefill_serial_uses_the_entry():
    contest = load_contest("qso_party_sn", SimpleNamespace())
    entry = SimpleNamespace(current_sn=7)
    assert contest.prefill_contact("", None, None, {}, entry=entry) == {"SentNr": "007"}


def test_recall_prefill_forwards_the_entry():
    calls = []

    class Contest:
        ZoneType = "CQ"

        def prefill_contact(self, call, band, mode, fields, entry=None):
            calls.append(entry)
            return {"SentNr": "001"}

    parent = SimpleNamespace(
        database=None,
        radio_state={"vfoa": 14000000, "mode": "CW"},
    )
    entry = object()

    prefill, _mismatched = contact_info.recall_prefill(
        parent,
        Contest(),
        "K1ABC",
        band=14.0,
        mode="CW",
        entry=entry,
    )

    assert calls == [entry]
    assert prefill == {"SentNr": "001"}
