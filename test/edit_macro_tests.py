"""The function-key macro files: reading them and saving an edited key."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PyQt6 import QtWidgets

from not1mm import fsutils
from not1mm.lib import edit_macro as edit_macro_module
from not1mm.lib.edit_macro import EditMacro, Macros


class FakeButton:
    def __init__(self):
        self._text = ""
        self._tooltip = ""

    def text(self):
        return self._text

    def setText(self, text):
        self._text = text

    def toolTip(self):
        return self._tooltip

    def setToolTip(self, text):
        self._tooltip = text


class FakeLabel:
    def __init__(self, text):
        self._text = text

    def text(self):
        return self._text


class FakeRun:
    def __init__(self, checked):
        self.checked = checked

    def isChecked(self):
        return self.checked


class FakeMain:
    def __init__(self, mode="CW", basename="cq_ww_cw", run_state=True):
        self.radio_state = {"mode": mode}
        self.contest = SimpleNamespace(BaseName=basename)
        self.pref = {"run_state": run_state}
        self.fkey_widgets = {"F1": FakeButton()}
        self.current_palette = None
        self.radioButton_run = FakeRun(run_state)
        self.messages = []

    def show_message_box(self, text, blocking=True):
        self.messages.append(text)


class FakeDialog:
    def __init__(self, function_key=None):
        self.function_key = function_key or FakeButton()
        self.macro_label = FakeLabel("F1: CQ CQ")
        self.the_macro = FakeLabel("CQ CQ TEST")
        self.old_label = "F1: CQ"
        self.old_macro = "CQ TEST"
        self.closed = False

    def close(self):
        self.closed = True


class FakeSignal:
    def connect(self, slot):
        self.slot = slot


class FakeEditDialog:
    instances = []

    def __init__(self, function_key, app_data_path, parent=None):
        self.function_key = function_key
        self.parent = parent
        self.accepted = FakeSignal()
        self.palette = None
        self.executed = False
        FakeEditDialog.instances.append(self)

    def setPalette(self, palette):
        self.palette = palette

    def exec(self):
        self.executed = True


def _macro_paths(monkeypatch, tmp_path):
    app = tmp_path / "app"
    user = tmp_path / "user"
    app.mkdir()
    user.mkdir()
    monkeypatch.setattr(fsutils, "APP_DATA_PATH", app)
    monkeypatch.setattr(fsutils, "USER_DATA_PATH", user)
    return app, user


def test_read_loads_the_run_macro(monkeypatch, tmp_path):
    app, _ = _macro_paths(monkeypatch, tmp_path)
    (app / "cwmacros.txt").write_text(
        "R|F1|CQ|CQ TEST\nS|F1|QRZ|QRZ?\n", encoding="utf-8"
    )
    main = FakeMain(run_state=True)
    Macros(main).read()

    button = main.fkey_widgets["F1"]
    assert button.text() == "F1: CQ"
    assert button.toolTip() == "CQ TEST"


def test_read_loads_the_sap_macro(monkeypatch, tmp_path):
    app, _ = _macro_paths(monkeypatch, tmp_path)
    (app / "cwmacros.txt").write_text(
        "R|F1|CQ|CQ TEST\nS|F1|QRZ|QRZ?\n", encoding="utf-8"
    )
    main = FakeMain(run_state=False)
    Macros(main).read()

    assert main.fkey_widgets["F1"].text() == "F1: QRZ"


def test_read_before_a_contest_is_loaded_does_nothing(monkeypatch, tmp_path):
    _macro_paths(monkeypatch, tmp_path)
    main = FakeMain(basename=None)
    Macros(main).read()
    assert main.fkey_widgets["F1"].text() == ""


def test_filename_reads_the_mode_specific_file(monkeypatch, tmp_path):
    app, user = _macro_paths(monkeypatch, tmp_path)
    (app / "rttymacros.txt").write_text("app", encoding="utf-8")
    main = FakeMain(mode="RTTY")
    assert Macros(main).filename() == app / "rttymacros.txt"

    (user / "rttymacros.txt").write_text("user", encoding="utf-8")
    assert Macros(main).filename() == user / "rttymacros.txt"

    contest = user / "cq_ww_cw" / "rttymacros.txt"
    contest.parent.mkdir()
    contest.write_text("contest", encoding="utf-8")
    assert Macros(main).filename() == contest


def test_filename_read_does_not_create_the_contest_copy(monkeypatch, tmp_path):
    app, user = _macro_paths(monkeypatch, tmp_path)
    (app / "cwmacros.txt").write_text("R|F1|CQ|CQ\n", encoding="utf-8")
    main = FakeMain()

    assert Macros(main).filename() == app / "cwmacros.txt"
    assert not (user / "cq_ww_cw").exists()
    assert not (user / "cwmacros.txt").exists()


def test_filename_write_creates_and_returns_the_contest_copy(monkeypatch, tmp_path):
    app, user = _macro_paths(monkeypatch, tmp_path)
    (app / "rttymacros.txt").write_text("R|F1|CQ|CQ\n", encoding="utf-8")
    main = FakeMain(mode="RTTY")

    path = Macros(main).filename(write=True)
    assert path == user / "cq_ww_cw" / "rttymacros.txt"
    assert path.read_text(encoding="utf-8") == "R|F1|CQ|CQ\n"
    assert (user / "rttymacros.txt").exists()


def test_save_rewrites_the_label_and_macro(monkeypatch, tmp_path):
    app, _ = _macro_paths(monkeypatch, tmp_path)
    (app / "cwmacros.txt").write_text("R|F1|CQ|CQ TEST\n", encoding="utf-8")
    main = FakeMain(run_state=True)
    macros = Macros(main)
    macros.read()
    macros.dialog = FakeDialog(main.fkey_widgets["F1"])
    macros._save()

    macro_file = main.fkey_widgets["F1"]
    assert macro_file.text() == "F1: CQ CQ"
    assert macro_file.toolTip() == "CQ CQ TEST"
    assert macros.dialog.closed is True
    assert (fsutils.USER_DATA_PATH / "cq_ww_cw" / "cwmacros.txt").read_text(
        encoding="utf-8"
    ) == "R|F1|CQ CQ|CQ CQ TEST\n"


@pytest.fixture(scope="module")
def app():
    instance = QtWidgets.QApplication.instance()
    return instance or QtWidgets.QApplication([])


def test_edit_macro_dialog_focuses_the_macro_field(app):
    button = QtWidgets.QPushButton("F1: CQ")
    button.setToolTip("CQ TEST")
    dialog = EditMacro(button, fsutils.APP_DATA_PATH)

    dialog.show()
    app.processEvents()

    assert dialog.focusWidget() is dialog.the_macro
    assert dialog.the_macro.cursorPosition() == len("CQ TEST")
    assert dialog.the_macro.selectedText() == ""
    dialog.close()
    dialog.deleteLater()


def test_edit_opens_a_modal_dialog_for_the_key(monkeypatch):
    main = FakeMain()
    key = main.fkey_widgets["F1"]
    FakeEditDialog.instances.clear()
    monkeypatch.setattr(edit_macro_module, "EditMacro", FakeEditDialog)

    Macros(main).edit(key)

    dialog = FakeEditDialog.instances[-1]
    assert dialog.function_key is key
    assert dialog.parent is main
    assert dialog.executed is True


def test_read_applies_each_entry_run_state(monkeypatch, tmp_path):
    app, _ = _macro_paths(monkeypatch, tmp_path)
    (app / "cwmacros.txt").write_text(
        "R|F1|CQ|CQ TEST\nS|F1|QRZ|QRZ?\n", encoding="utf-8"
    )
    run_entry = SimpleNamespace(run_state=True, fkey_widgets={"F1": FakeButton()})
    sp_entry = SimpleNamespace(run_state=False, fkey_widgets={"F1": FakeButton()})
    main = SimpleNamespace(
        radio_state={"mode": "CW"},
        contest=SimpleNamespace(BaseName="cq_ww_cw"),
        pref={},
        log_entries=[run_entry, sp_entry],
    )

    Macros(main).read()

    assert run_entry.fkey_widgets["F1"].text() == "F1: CQ"
    assert run_entry.fkey_widgets["F1"].toolTip() == "CQ TEST"
    assert sp_entry.fkey_widgets["F1"].text() == "F1: QRZ"
    assert sp_entry.fkey_widgets["F1"].toolTip() == "QRZ?"


def test_save_uses_owning_entry_run_state_section(monkeypatch, tmp_path):
    app, _ = _macro_paths(monkeypatch, tmp_path)
    (app / "cwmacros.txt").write_text(
        "R|F1|CQ|CQ TEST\nS|F1|CQ|CQ TEST\n", encoding="utf-8"
    )
    button = FakeButton()
    entry = SimpleNamespace(run_state=False, fkey_widgets={"F1": button})
    main = FakeMain(run_state=True)
    main.log_entry = entry
    macros = Macros(main)
    macros._macro_entry = entry
    macros.dialog = FakeDialog(button)

    macros._save()

    content = (fsutils.USER_DATA_PATH / "cq_ww_cw" / "cwmacros.txt").read_text(
        encoding="utf-8"
    )
    assert "S|F1|CQ CQ|CQ CQ TEST" in content
    assert "R|F1|CQ|CQ TEST" in content
    assert "R|F1|CQ CQ|CQ CQ TEST" not in content
    assert button.text() == "F1: CQ CQ"
    assert button.toolTip() == "CQ CQ TEST"


def test_edit_accepts_entry_context(monkeypatch):
    main = FakeMain()
    key = main.fkey_widgets["F1"]
    entry = SimpleNamespace(run_state=False)
    FakeEditDialog.instances.clear()
    monkeypatch.setattr(edit_macro_module, "EditMacro", FakeEditDialog)
    macros = Macros(main)

    macros.edit(entry, key)

    dialog = FakeEditDialog.instances[-1]
    assert dialog.function_key is key
    assert dialog.parent is main
    assert macros._macro_entry is entry
