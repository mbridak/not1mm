"""Shared harness for running contest plugins headlessly against a test log.

A contest plugin is a class, and it reaches the not1mm main window through
``self.parent``.  ``ContestHarness``
stands in for that main window: it owns a real on-disk
:class:`~not1mm.lib.database.DataBase`, a real cty.dat lookup, and stubs for the
handful of widgets ``imp_adif`` / ``cabrillo`` / ``edi`` touch.  With
``plugin_common.QProgressDialog`` stubbed no ``QApplication`` is needed.

The plugin lives in ``not1mm/plugins/<plugin>.py`` and its fixtures in
``not1mm/contest/<plugin>/``::

    not1mm/contest/<plugin>/<case>.adif   # input QSOs
    not1mm/contest/<plugin>/<case>.json   # station + contest settings
    not1mm/contest/<plugin>/<case>.log    # expected Cabrillo (or <case>.edi)

``<case>`` is conventionally the station callsign, so one contest can carry
several logs logged under different callsigns.
"""

from __future__ import annotations

import ast
import json
import os
import re
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import not1mm
from not1mm.lib.contest import load_contest
from not1mm.lib.database import DataBase

# Some contests score from the *local* clock - the Remembrance Day Contest
# triples a contact logged between 0100 and 0600 local time (rule 10.5), and a
# logger can only take "local" from the machine it runs on.  Pin the tests to
# UTC so a golden log is the same wherever they run.  This is a neutral
# default, not a statement about any contest: a test that needs another zone
# has to set TZ and call tzset() itself, and put it back afterwards.
os.environ["TZ"] = "UTC"
time.tzset()

DATA_DIR = Path(not1mm.__file__).parent / "data"
CONTEST_DIR = Path(not1mm.__file__).parent / "contest"

# Deliberately synthetic.  The version is pinned so ``CREATED-BY`` in the
# golden Cabrillo files does not churn on every release bump.
VERSION_PIN = "0.0.0-test"

CTY = json.loads((DATA_DIR / "cty.json").read_text(encoding="utf-8"))

PLUGIN_DIR = Path(not1mm.__file__).parent / "plugins"

# Entry-owned names that plugins currently reach through ``self.parent``.
# Global services (database, station, contest_settings, radio_state, ...)
# are deliberately not in this set: they stay on the main window.
ENTRY_PROXY_NAMES = frozenset(
    {
        "contact",
        "previous_contact",
        "clearinputs",
        "save_contact",
        "run_state",
        "cw_entry_visible",
        "last_focus",
        "oldtext",
        "esm_dict",
        "esm_call_sent",
        "sandpfreq",
        "current_sn",
        "current_widget_object",
        "_contact_info",
        "_entry_prefill",
        "is_dupe",
        "fields",
        "callsign",
        "extra_edits",
        "exch_label",
        "set_rst",
        "entry_focus_in",
        "settle_tab_focus",
        "highlight_599",
        "entry_focus_out",
        "space_in_entry",
        "get_sn",
        "check_esm_with_enter",
        "check_esm",
        "entry_field_changed",
        "callsign_changed",
        "callsign_command",
        "callsign_commit",
        "grab_spot",
        "set_dupe_indicator",
        "check_callsign",
        "set_running",
        "toggle_run_sp",
        "run_sp_buttons_clicked",
        "toggle_cw_entry",
        "handle_text_change",
        "cwspeed_spinbox_changed",
        "apply_cw_preferences",
        "hide_cw_indicators",
        "set_cw_speed",
        "start_auto_cq",
        "stop_auto_cq",
        "radio_housekeeping",
        "bind_band_mode_selector",
        "change_to_band_and_mode",
        "set_band_indicator",
        "apply_band_preferences",
        "configure_band_modes",
        "fkey_widgets",
        "bind_macro_buttons",
        "bind_command_buttons",
        "show_CW_macros",
        "show_command_buttons",
        "make_button_blue",
        "make_button_green",
        "restore_button_color",
        "next_field",
        "tab_next",
        "process_macro",
        "process_function_key",
        "cw_speed",
        "cw_entry",
        "radioButton_run",
        "radioButton_sp",
        "leftdot",
        "cwprogressBar",
        "rightdot",
        "radio_icon",
        "server_icon",
        "dupe_indicator",
        "history_info",
        "heading_distance",
        "dx_entity",
        "Button_Row1",
        "Button_Row2",
        "Command_Buttons",
        "log_it",
        "wipe",
        "esc_stop",
        "mark",
        "spot_it",
        "edit",
        "store",
        "qrz",
        *(f"F{index}" for index in range(1, 13)),
    }
)


class EntryFacade:
    """Explicit entry argument paired with a fake main window.

    Reads and writes forward to the fake host, so the entry keeps sharing the
    same fields, contact and history widgets that existing tests already
    assert against while plugins migrate to an explicit ``entry`` argument.
    """

    def __init__(self, host):
        object.__setattr__(self, "_host", host)

    def __getattr__(self, name):
        return getattr(self.__dict__["_host"], name)

    def __setattr__(self, name, value):
        setattr(self.__dict__["_host"], name, value)


def count_entry_proxy_references(source: str) -> dict[str, int]:
    """Count entry-owned ``parent.<name>`` / ``self.parent.<name>`` references."""
    counts: Counter[str] = Counter()
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute) or node.attr not in ENTRY_PROXY_NAMES:
            continue
        value = node.value
        is_parent = isinstance(value, ast.Name) and value.id == "parent"
        is_self_parent = (
            isinstance(value, ast.Attribute)
            and value.attr == "parent"
            and isinstance(value.value, ast.Name)
            and value.value.id == "self"
        )
        if is_parent or is_self_parent:
            counts[node.attr] += 1
    return dict(sorted(counts.items()))


def entry_proxy_references(root: Path = PLUGIN_DIR) -> dict[str, dict[str, int]]:
    """Map each contest plugin to its remaining entry-owned proxy references."""
    references = {}
    for path in sorted(root.glob("*.py")):
        if path.stem in {"__init__", "base"}:
            continue
        counts = count_entry_proxy_references(path.read_text(encoding="utf-8"))
        if counts:
            references[path.stem] = counts
    return references


def cty_facts(call):
    """The continent and primary prefix cty.dat gives a call."""
    result = cty_lookup(call)
    item = result.get(next(iter(result))) if result else {}
    return {
        "Continent": item.get("continent", ""),
        "CountryPrefix": item.get("primary_pfx", ""),
    }


def points_of(contest):
    """Points for the contact parked on a fake main window."""
    return contest.points(contest.parent.contact)


def cty_lookup(callsign: str) -> dict | None:
    """Look a callsign up in cty.dat.

    Same result as ``MainWindow.cty_lookup`` -- it returns a one-entry
    ``{matched_prefix: entry}`` dict -- but keys straight into the table instead
    of scanning all 30k entries once per prefix.
    """
    callsign = callsign.upper()
    for count in reversed(range(len(callsign))):
        searchitem = callsign[: count + 1]
        item = CTY.get(searchitem)
        if item is None:
            continue
        if item.get("exact_match"):
            if searchitem == callsign:
                return {searchitem: item}
            continue
        return {searchitem: item}
    return None


class DummyProgress:
    """Stand-in for ``QProgressDialog``: no Qt, no event loop."""

    def __init__(self, *args, **kwargs): ...

    def setWindowModality(self, *args): ...

    def setValue(self, *args): ...

    def wasCanceled(self):
        return False

    def close(self): ...


class Stub:
    """Permissive stand-in for the widgets the plugins poke at.

    Attribute access yields another callable Stub, so chains like
    ``self.field3.findChild(QLabel).setText(...)`` work, and it is falsy so
    ``if self.actionStatistics.isChecked():`` takes the else branch.
    """

    def __getattr__(self, _name):
        return lambda *args, **kwargs: Stub()

    def __bool__(self):
        return False


class FakeLineEdit:
    """Stand-in for a ``QLineEdit``."""

    def __init__(self, text: str = "", upper: bool = False):
        self._text = text
        self.upper = upper

    def text(self) -> str:
        return self._text.upper() if self.upper else self._text

    def setText(self, text: str) -> None:  # noqa: N802
        self._text = text

    def __getattr__(self, _name):
        """Any other QLineEdit method (setAccessibleName, show, ...) is a no-op."""
        return lambda *args, **kwargs: None


def pin_versions(monkeypatch, pin: str = VERSION_PIN) -> None:
    """Freeze every version-ish global so exported logs are byte-stable.

    ``__version__`` is bound into each plugin module at import time by
    ``from not1mm.lib.version import __version__``, so patching the source
    module is not enough: every plugin module gets its own copy.
    """
    for name, module in list(sys.modules.items()):
        if not (name == "not1mm.lib.version" or name.startswith("not1mm.plugins.")):
            continue
        for attr, value in list(vars(module).items()):
            if attr.endswith("version__") and isinstance(value, str):
                monkeypatch.setattr(module, attr, pin)


# A field is ``<TAG:length>value``; an optional trailing ``:type`` is ignored.
_ADIF_FIELD = re.compile(r"<([A-Za-z0-9_]+):(\d+)(?::[A-Za-z])?>")


def validate_adif_lengths(path: Path) -> None:
    """Fail loudly on ADIF length prefixes that do not match their value.

    ``adif_io`` silently truncates a field whose declared length is too short,
    which turns an authoring typo into a bogus golden file.

    The check assumes a declared value contains no literal ``<``; that is true
    of the test logs and keeps the diagnostic exact.
    """
    text = path.read_bytes().decode("ascii", errors="replace")
    for match in _ADIF_FIELD.finditer(text):
        tag, length = match.group(1), int(match.group(2))
        value = text[match.end() : match.end() + length]
        if len(value) < length:
            raise AssertionError(f"{path.name}: <{tag}:{length}> runs past end of file")
        if "<" in value:
            raise AssertionError(
                f"{path.name}: <{tag}:{length}> is too long (swallows the next field)"
            )
        following = text[match.end() + length : match.end() + length + 1]
        if following and following not in "<>\r\n":
            raise AssertionError(
                f"{path.name}: <{tag}:{length}> is too short (next char {following!r})"
            )


def export_record_count(path: Path) -> int:
    """Number of QSO records in an exported Cabrillo (``.log``) or EDI file."""
    text = path.read_bytes().decode("utf-8", errors="replace")
    if path.suffix == ".edi":
        marker = text.find("[QSORecords;")
        body = text[marker:] if marker != -1 else ""
        return sum(1 for line in body.splitlines() if re.match(r"^\d{6};", line))
    return sum(1 for line in text.splitlines() if line.startswith("QSO: "))


@dataclass(frozen=True)
class Case:
    """One contest log fixture: an ADIF input and its expected export."""

    contest: str  # plugin module name, e.g. "euhfc"
    name: str  # case label, conventionally the station callsign
    directory: Path  # the contest directory holding <name>.adif/.json/.log

    @property
    def adif(self) -> Path:
        return self.directory / f"{self.name}.adif"

    @property
    def config(self) -> Path:
        return self.directory / f"{self.name}.json"

    def golden(self, suffix: str) -> Path:
        """Expected export: ``<name>.log`` for Cabrillo, ``<name>.edi`` for VHF."""
        return self.directory / f"{self.name}.{suffix}"

    @property
    def exports(self) -> bool:
        """Whether the plugin writes a Cabrillo/EDI log to compare against.

        A couple of plugins have no log output at all - RandomGram submits a
        list of the groups it received, not a Cabrillo - and their fixture
        carries ``"export": false`` so the runner checks their scoring only.
        """
        config = json.loads(self.config.read_text(encoding="utf-8"))
        return bool(config.get("export", True))

    @property
    def id(self) -> str:
        return f"{self.contest}/{self.name}"


def discover_cases(root: Path = CONTEST_DIR) -> list[Case]:
    """Find every ``<contest>/<case>.adif`` fixture under *root*."""
    cases: list[Case] = []
    if not root.is_dir():
        return cases
    for contest_dir in sorted(child for child in root.iterdir() if child.is_dir()):
        for adif in sorted(contest_dir.glob("*.adif")):
            cases.append(Case(contest_dir.name, adif.stem, contest_dir))
    return cases


class FakeField:
    """A Qt-free stand-in for ``not1mm.lib.fields.EntryField``."""

    def __init__(self, box, edit):
        self.box = box
        self.spec = box.spec
        self.name = box.spec.name
        self.edit = edit
        self.frame = object()
        self.label = FakeLineEdit(
            box.label if box.label is not None else box.spec.label
        )

    def set_label(self, text):
        self.label.setText(text or "")

    def set_accessible(self, name): ...

    def clear(self):
        self.edit.setText("")


class FakeFields:
    """The ``Fields`` API for a headless parent.

    It records the boxes ``ContestBase.interface()`` configures, so the shared
    harness keeps working without a QApplication.
    """

    def __init__(self, parent):
        self.parent = parent
        self.callsign = parent.callsign
        self._fields: dict[str, FakeField] = {}

    def configure(self, boxes):
        names = tuple(box.spec.name for box in boxes)
        if tuple(self._fields) != names:
            self._fields = {
                box.spec.name: FakeField(box, FakeLineEdit(upper=box.spec.upper))
                for box in boxes
            }
        else:
            for box in boxes:
                self._fields[box.spec.name].box = box
        return False

    def __iter__(self):
        return iter(self._fields.values())

    def __getattr__(self, name):
        if name == "CallSignText":
            return self.__dict__["callsign"]
        fields = self.__dict__.get("_fields", {})
        if name in fields:
            return fields[name].edit
        raise AttributeError(name)

    def field(self, name):
        return self._fields.get(name)

    def edit(self, name, default=None):
        if name in ("callsign", "CallSignText"):
            return self.callsign
        field = self._fields.get(name)
        return field.edit if field is not None else default

    def names(self):
        return tuple(self._fields)

    def all_names(self):
        return tuple(self._fields)

    def display_order(self):
        return (self.callsign,) + tuple(field.edit for field in self._fields.values())

    def all_order(self):
        return self.display_order()

    def index(self, edit):
        try:
            return self.all_order().index(edit)
        except ValueError:
            return None

    def field_for_edit(self, edit):
        for field in self._fields.values():
            if field.edit is edit:
                return field
        return None

    def last_field(self):
        for field in reversed(self._fields.values()):
            return field
        return None

    def last_edit(self):
        field = self.last_field()
        return field.edit if field is not None else self.callsign

    def report_edits(self):
        return tuple(
            self._fields[name].edit
            for name in ("SNTText", "RCVText")
            if name in self._fields
        )

    def by_column(self, column):
        for field in self._fields.values():
            if field.spec.column == column:
                return field
        return None

    def clear_exchange(self):
        for name, field in self._fields.items():
            if name not in ("SNTText", "RCVText"):
                field.edit.setText("")

    def apply_font(self, *args, **kwargs): ...

    def apply_palette(self, palette): ...

    def apply_upper(self): ...


class ContestHarness:
    """Just enough of the main window to drive a plugin's import and export."""

    def __init__(self, contest_name: str, case: Case, tmp_path: Path, monkeypatch=None):
        config = json.loads(case.config.read_text(encoding="utf-8"))
        self.case = case
        self.pref = {"contest": 1, "run_state": False, **config.get("pref", {})}
        self.database = DataBase(
            str(tmp_path / "contest.db"),
            DATA_DIR,
            current_contest=self.pref["contest"],
        )
        self.station = dict(config.get("station", {}))
        self.contest_settings = dict(config.get("contest_settings", {}))
        self.ctyfile = CTY
        self.cty_lookup = cty_lookup
        self.messages: list[str] = []
        self.show_message_box = self.messages.append
        self.filepicker = lambda _kind: str(case.adif)
        self.callsign = FakeLineEdit()
        self.sent = FakeLineEdit("599")
        self.receive = FakeLineEdit("599")
        self.other_1 = FakeLineEdit()
        self.other_2 = FakeLineEdit()
        self.exch_label = FakeLineEdit()
        self.fields = FakeFields(self)
        self.after_fields_rebuilt = lambda: None
        self.contact = {}
        self.is_dupe = 0
        self.dupes = 0
        self.RoverLocation = ""
        self.radio_state = {"vfoa": 0, "mode": ""}
        self.log_window = Stub()
        self.actionStatistics = Stub()
        self.statistics_window = Stub()
        self.score = Stub()
        self.mults = Stub()
        self.progress_dialog = None
        self._ready = True
        self.entry = EntryFacade(self)

        self.contest = load_contest(contest_name, self)

        # The plugin's module exists from here on, so pin the versions an
        # exported log would otherwise carry.  It has to happen after the
        # import: a plugin binds `__version__` into its own namespace with
        # `from not1mm.lib.version import __version__`, so pinning only
        # not1mm.lib.version is not enough.
        if monkeypatch is not None:
            pin_versions(monkeypatch)

        # The app runs init_contest() when a contest is loaded, and some plugins
        # park scoring state there (wag's is_german, for one).
        self.contest.init_contest(self.entry)

    def __getattr__(self, name):
        """Permissive stand-in for the widgets init_contest()/interface() touch."""
        if name.startswith("_") or "_ready" not in self.__dict__:
            raise AttributeError(name)
        stub = Stub()
        object.__setattr__(self, name, stub)
        return stub

    def _is_dupe(self, contact) -> bool:
        """Mirror MainWindow's dupe question: the contest answers it."""
        return self.contest.is_dupe(
            contact.get("Call", ""),
            contact.get("Band"),
            contact.get("Mode", ""),
            contact=contact,
            entry=self.entry,
        )

    def score_log(self) -> None:
        """Compute Points for every logged contact, the way live logging would.

        ``imp_adif`` maps ADIF records but only 16 of 96 plugins recompute
        ``Points`` in ``recalculate_mults``, so an imported log otherwise claims
        a score of zero.  To get the dupe decision right the log is replayed:
        each contact is checked against the database as it stood *before* it was
        logged, exactly like ``MainWindow`` does on entry, then re-inserted.
        """
        contacts = self.database.fetch_all_contacts_asc()
        self.database.exec_sql_commit(
            "delete from dxlog where ContestNR = ?;", (self.pref["contest"],)
        )
        self.dupes = 0
        for contact in contacts:
            self.contact = contact
            # the rig would be sitting on this contact's band/mode
            self.radio_state = {
                "vfoa": contact.get("Freq", 0) * 1000,
                "mode": contact.get("Mode", ""),
            }
            self.is_dupe = 1 if self._is_dupe(contact) else 0
            if self.is_dupe:
                self.dupes += 1
            contact["Points"] = 0 if self.is_dupe else self.contest.points(contact)
            self.database.log_contact(contact)
        self.contest.recalculate_mults()

    def export(self, home: Path) -> Path | None:
        """Score the log, run the plugin's export, return the file written."""
        from not1mm.lib import plugin_common

        self.score_log()
        if self.contest.WritesEDI:
            plugin_common.generate_edi(self)
            produced = sorted(home.glob("*.edi"))
        else:
            plugin_common.generate_cabrillo(self, "utf-8")
            produced = sorted(home.glob("*.log"))
        return produced[-1] if produced else None
