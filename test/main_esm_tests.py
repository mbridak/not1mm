"""Main window focus changes route ESM to the current log entry."""

from types import SimpleNamespace

from not1mm.__main__ import MainWindow


def test_focus_change_passes_the_current_entry_to_process_esm():
    entry = object()
    focused = object()
    calls = []
    contest = SimpleNamespace(
        UsesESM=True,
        process_esm=lambda passed_entry, **kwargs: calls.append((passed_entry, kwargs)),
    )
    host = SimpleNamespace(use_esm=True, contest=contest, log_entry=entry)

    MainWindow.on_focus_changed(host, focused)

    assert calls == [(entry, {"new_focused_widget": focused})]


def test_focus_change_skips_esm_when_disabled():
    calls = []
    contest = SimpleNamespace(
        UsesESM=True,
        process_esm=lambda *args, **kwargs: calls.append(True),
    )
    host = SimpleNamespace(use_esm=False, contest=contest, log_entry=object())

    MainWindow.on_focus_changed(host, object())

    assert calls == []
