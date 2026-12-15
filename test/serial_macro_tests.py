"""Tests for serial exchange resolution in F3 macros and ESM."""

from pathlib import Path
from types import SimpleNamespace

import not1mm
from not1mm.__main__ import MainWindow
from not1mm.lib.contest import load_contest
from not1mm.lib.database import DataBase

DATA_DIR = Path(not1mm.__file__).parent / "data"


class FakeEdit:
    def __init__(self, text=""):
        self._text = str(text)

    def text(self):
        return self._text

    def setText(self, text):
        self._text = str(text)

    def toolTip(self):
        return self._text


class FakeFields:
    def __init__(self, boxes, callsign=""):
        self._edits = {name: FakeEdit("599" if "SNT" in name or "RCV" in name else "") for name in boxes}
        self.callsign = FakeEdit(callsign)

    def edit(self, name):
        if name in ("callsign", "CallSignText"):
            return self.callsign
        return self._edits.get(name)

    def by_column(self, column):
        for name, edit in self._edits.items():
            if column == "SentNr" and "SntNr" in name:
                return SimpleNamespace(edit=edit)
        return None

    def __getattr__(self, name):
        edits = self.__dict__.get("_edits", {})
        if name in edits:
            return edits[name]
        raise AttributeError(name)

    def __iter__(self):
        for name, edit in self._edits.items():
            col = "SNT" if "SNT" in name else ("RCV" if "RCV" in name else ("SentNr" if "SntNr" in name else ""))
            yield SimpleNamespace(name=name, edit=edit, spec=SimpleNamespace(column=col))


class ContestHarness:
    """Harness connecting real DataBase, real MainWindow macro processing, and Contest ESM."""

    process_macro = MainWindow.process_macro
    get_sn = MainWindow.get_sn
    format_serial = MainWindow.format_serial
    format_rst = MainWindow.format_rst
    extra_edits = MainWindow.extra_edits

    def __init__(self, contest_name: str, tmp_path):
        self.pref = {
            "contest": 1,
            "run_state": True,
            "cwsentrst": "5NN",
            "cwpaddingchar": "T",
            "cwpaddinglength": 3,
            "cwserial_0": "0",
            "cwserial_1": "1",
            "cwserial_9": "9",
            "esm_send_corrected_call": False,
        }
        self.database = DataBase(
            str(tmp_path / "contest.db"),
            DATA_DIR,
            current_contest=self.pref["contest"],
        )
        self.radio_state = {"mode": "CW", "vfoa": 14025000}
        self.station = {"Call": "K1ABC", "GridSquare": "FN31"}
        self.contest_settings = {"SentExchange": ""}
        self.current_sn = None
        self.previous_contact = {}
        self.contact = {}
        self.is_dupe = 0
        self.current_widget_object = None
        self.esm_call_sent = ""
        self.sent_buttons = []
        self.sent_macros = []

        self.contest = load_contest(contest_name, self)
        boxes = [box.spec.name for box in self.contest.entry_boxes()]
        self.fields = FakeFields(boxes)
        self.callsign = self.fields.callsign

        self.F3 = FakeEdit("{SNT} {EXCH}")
        self.esm_dict = {
            "CQ": FakeEdit("{MYCALL} TEST"),
            "HISCALL": FakeEdit("{HISCALL}"),
            "EXCH": self.F3,
            "AGN": FakeEdit("AGN?"),
            "QRZ": FakeEdit("TU {MYCALL} QRZ"),
            "MYCALL": FakeEdit("{MYCALL}"),
            "QSOB4": FakeEdit("QSO B4"),
        }
        for index in range(1, 13):
            setattr(self, f"F{index}", getattr(self, f"F{index}", FakeEdit(f"F{index}")))

    def restore_button_color(self, button):
        pass

    def make_button_green(self, button):
        pass

    def process_function_key(self, button):
        self.sent_buttons.append(button)
        macro_text = button.toolTip() if hasattr(button, "toolTip") else str(button)
        expanded = self.process_macro(macro_text)
        self.sent_macros.append(expanded)

    def save_contact(self):
        sn = int(self.current_sn or 1)
        contact = {
            "Call": self.callsign.text(),
            "SentNr": sn,
            "NR": self.fields.edit("RcvNrText").text() if self.fields.edit("RcvNrText") else "001",
            "ContestNR": self.pref["contest"],
            "TS": "2026-12-15 12:00:00",
            "Freq": 14.025,
            "Mode": "CW",
            "Band": 14.0,
            "Run1Run2": 1,
        }
        self.database.log_contact(contact)
        self.previous_contact = dict(contact)
        self.current_sn = None


def test_f3_macro_default_exchange_fallback(tmp_path):
    """When SentExchange is empty, F3 {SNT} {EXCH} falls back to DefaultContestExchange (#)."""
    harness = ContestHarness("cq_wpx_cw", tmp_path)
    assert harness.contest.DefaultContestExchange == "#"
    assert harness.contest_settings["SentExchange"] == ""
    assert harness.current_sn is None

    # Before entering callsign or logging, F3 resolves to serial 1
    result_cut = harness.process_macro("{SNT} {EXCH}", cut=True)
    assert result_cut == "5NN TT1"

    result_uncut = harness.process_macro("{SNT} {EXCH}", cut=False)
    assert result_uncut == "599 001"


def test_f3_explicit_sent_exchange_overrides_default(tmp_path):
    """An explicit SentExchange in settings overrides DefaultContestExchange."""
    harness = ContestHarness("cq_wpx_cw", tmp_path)
    harness.contest_settings["SentExchange"] = "123"

    result = harness.process_macro("{SNT} {EXCH}", cut=True)
    assert result == "5NN 123"


def test_f3_serial_advancement_across_qsos(tmp_path):
    """F3 sends incremented serial numbers as QSOs are logged into database."""
    harness = ContestHarness("ttc_spcwc", tmp_path)
    assert harness.contest.DefaultContestExchange == "#"

    # Contact 1: serial 1
    harness.callsign.setText("W1AW")
    assert harness.process_macro("{SNT} {EXCH}") == "5NN TT1"
    # Idempotent: repeat sending exchange does not increment
    assert harness.process_macro("{SNT} {EXCH}") == "5NN TT1"

    # Save contact 1
    harness.save_contact()
    assert harness.current_sn is None

    # Contact 2: serial 2
    harness.callsign.setText("K3LR")
    assert harness.process_macro("{SNT} {EXCH}") == "5NN TT2"
    harness.save_contact()

    # Contact 3: serial 3
    harness.callsign.setText("DL1ABC")
    assert harness.process_macro("{SNT} {EXCH}") == "5NN TT3"


def test_esm_run_mode_sends_exchange_with_serial(tmp_path):
    """ESM in Run mode sends HISCALL + EXCH with correct serial, then logs and advances."""
    harness = ContestHarness("cq_wpx_cw", tmp_path)
    harness.pref["run_state"] = True

    # 1. Enter callsign and press Enter in callsign box
    harness.callsign.setText("W1AW")
    harness.contest.process_esm(new_focused_widget=harness.callsign, with_enter=True)

    assert harness.esm_dict["HISCALL"] in harness.sent_buttons
    assert harness.esm_dict["EXCH"] in harness.sent_buttons
    assert "W1AW" in harness.sent_macros
    assert "5NN TT1" in harness.sent_macros

    # 2. Receive report into RcvNrText and press Enter to log
    rcv_edit = harness.fields.edit("RcvNrText")
    rcv_edit.setText("005")
    harness.sent_buttons.clear()
    harness.sent_macros.clear()
    harness.contest.process_esm(new_focused_widget=rcv_edit, with_enter=True)

    assert harness.esm_dict["QRZ"] in harness.sent_buttons

    # 3. Next QSO: enter new callsign and press Enter
    harness.callsign.setText("K3LR")
    harness.sent_buttons.clear()
    harness.sent_macros.clear()
    harness.contest.process_esm(new_focused_widget=harness.callsign, with_enter=True)

    assert harness.esm_dict["EXCH"] in harness.sent_buttons
    assert "5NN TT2" in harness.sent_macros


def test_esm_sp_mode_sends_exchange_with_serial(tmp_path):
    """ESM in S&P mode sends EXCH with correct serial when exchange is complete."""
    harness = ContestHarness("cq_wpx_cw", tmp_path)
    harness.pref["run_state"] = False

    harness.callsign.setText("W1AW")
    rcv_edit = harness.fields.edit("RcvNrText")
    rcv_edit.setText("005")

    harness.contest.process_esm(new_focused_widget=rcv_edit, with_enter=True)

    assert harness.esm_dict["EXCH"] in harness.sent_buttons
    assert "5NN TT1" in harness.sent_macros
