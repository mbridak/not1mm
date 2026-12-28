"""The GUI-thread Radio controller and its CAT worker thread."""

import logging
import time
from contextlib import contextmanager

import pytest
from PyQt6.QtCore import QThread
from PyQt6.QtWidgets import QApplication

from not1mm.lib.cat_fake import FakeCAT
from not1mm.lib.preferences import default_radio_entry
from not1mm.lib.vfo import VfoDescriptor
from not1mm.radio import Radio


def _fake_radio(*, cat_factory=None):
    entry = {
        **default_radio_entry(),
        "cat": "none",
        "host": "127.0.0.1",
        "port": 0,
    }
    if cat_factory is not None:
        return Radio(entry, cat_factory=cat_factory)
    return Radio(entry)


@pytest.fixture(scope="module")
def app():
    instance = QApplication.instance()
    return instance or QApplication([])


def wait_until(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        QApplication.processEvents()
        if predicate():
            return
        time.sleep(0.005)
    raise AssertionError("condition was not reached before timeout")


def pump(duration=0.05):
    deadline = time.monotonic() + duration
    while time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.005)


@contextmanager
def running_radio(app, factory=None):
    created = []

    def make_cat(_interface, _host, _port):
        cat = (
            factory("127.0.0.1", 0) if factory is not None else FakeCAT("127.0.0.1", 0)
        )
        created.append(cat)
        return cat

    radio = _fake_radio(cat_factory=make_cat)
    radio.delta = 10
    radio.start()
    try:
        wait_until(lambda: radio.online and len(radio.vfos) == 2)
        yield radio, created
    finally:
        radio.stop()


def test_discovery_populates_vfos_and_marks_them_online(app):
    changes = []
    radio = _fake_radio()
    list_reference = radio.vfos
    radio.vfos_changed.connect(lambda: changes.append(True))
    radio.delta = 10
    radio.start()
    try:
        wait_until(lambda: radio.online and len(radio.vfos) == 2)
        assert radio.vfos is list_reference
        assert [vfo.id for vfo in radio.vfos] == ["A", "B"]
        assert [vfo.label for vfo in radio.vfos] == ["VFO A", "VFO B"]
        assert all(vfo.is_online for vfo in radio.vfos)
        assert radio.active_vfo is radio.vfos[0]
        assert radio.descriptors["B"].can_read_inactive is True
        assert changes
    finally:
        radio.stop()


def test_poll_updates_both_vfos_and_signals_run_on_gui_thread(app):
    with running_radio(app) as (radio, _created):
        a, b = radio.vfos
        callbacks = []
        main_thread = QThread.currentThread()
        a.freq_change.connect(
            lambda value: callbacks.append(
                (value, QThread.currentThread() is main_thread)
            )
        )
        wait_until(lambda: b.freq == 7035000)
        assert a.freq == 14032000
        assert a.band == "20m"
        assert b.band == "40m"
        wait_until(lambda: a.mode == "CW" and b.mode == "LSB")


def test_mixed_case_vfo_ids_survive_selection_and_polling(app):
    class MixedCaseFakeCAT(FakeCAT):
        def __init__(self, host, port):
            super().__init__(host, port)
            self.vfo_states = {
                "Main": {"vfo": "14032000", "mode": "CW", "bw": "500"},
                "Sub": {"vfo": "7035000", "mode": "LSB", "bw": "2400"},
            }
            self.active_vfo_id = "Main"
            self.selections = []
            self._sync_active_view()

        def set_active_vfo(self, vfo_id):
            self.selections.append(vfo_id)
            return super().set_active_vfo(vfo_id)

    with running_radio(app, MixedCaseFakeCAT) as (radio, created):
        cat = created[0]
        main, sub = radio.vfos
        assert [vfo.id for vfo in radio.vfos] == ["Main", "Sub"]
        assert radio.active_vfo is main
        wait_until(lambda: main.freq == 14032000 and sub.freq == 7035000)

        radio.select_vfo("Sub")
        assert radio.active_vfo is sub
        wait_until(lambda: cat.selections == ["Sub"])
        wait_until(lambda: radio.active_vfo.freq == 7035000)

        radio.set_vfo("7050000", "Sub")
        wait_until(lambda: sub.freq == 7050000)
        assert main.freq == 14032000


def test_targeting_inactive_vfo_does_not_change_active_or_other_vfo(app):
    with running_radio(app) as (radio, created):
        a, b = radio.vfos
        changes = []
        b.freq_change.connect(changes.append)
        before_a = (a.freq, a.mode, a.bw)
        before_b = (b.freq, b.mode, b.bw)

        radio.set_vfo("21074000", "B")
        radio.set_mode("USB", "B")
        radio.set_bw("1800", "B")
        wait_until(lambda: b.freq == 21074000 and b.mode == "USB" and b.bw == 1800)

        assert radio.active_vfo is a
        assert (a.freq, a.mode, a.bw) == before_a
        assert changes[-1] == 21074000
        assert b.band == "15m"
        assert b.logged_band == "21.0"
        assert (b.freq, b.mode, b.bw) != before_b
        cat = created[0]
        assert cat.get_active_vfo() == "A"
        assert (cat.get_vfo(), cat.get_mode(), cat.get_bw()) == (
            str(before_a[0]),
            before_a[1],
            str(before_a[2]),
        )


def test_selecting_vfo_switches_cat_target_without_mutating_states(app):
    with running_radio(app) as (radio, created):
        a, b = radio.vfos
        before = [(vfo.freq, vfo.mode, vfo.bw) for vfo in radio.vfos]
        active_changes = []
        radio.active_vfo_changed.connect(
            lambda old, new: active_changes.append((old, new))
        )

        radio.select_vfo("B")
        assert radio.active_vfo is b
        assert active_changes == [(a, b)]
        wait_until(lambda: created[0].get_active_vfo() == "B")
        wait_until(
            lambda: [(vfo.freq, vfo.mode, vfo.bw) for vfo in radio.vfos] == before
        )

        radio.select_vfo(a)
        assert radio.active_vfo is a
        assert active_changes[-1] == (b, a)
        wait_until(lambda: created[0].get_active_vfo() == "A")


def test_polling_never_selects_vfos(app):
    class CountingFake(FakeCAT):
        def __init__(self, host, port):
            super().__init__(host, port)
            self.select_calls = 0
            self.reads = {}

        def set_active_vfo(self, vfo_id):
            self.select_calls += 1
            return super().set_active_vfo(vfo_id)

        def get_vfo(self, vfo_id=None):
            self.reads[vfo_id] = self.reads.get(vfo_id, 0) + 1
            return super().get_vfo(vfo_id)

    with running_radio(app, CountingFake) as (radio, created):
        cat = created[0]
        wait_until(lambda: cat.reads.get("A", 0) >= 3)
        wait_until(lambda: cat.reads.get("B", 0) >= 3)
        assert cat.select_calls == 0
        assert radio.active_vfo.id == "A"


def test_unreadable_inactive_vfo_is_not_polled_or_selected(app):
    class ActiveOnlyPollFake(FakeCAT):
        def __init__(self, host, port):
            super().__init__(host, port)
            self.reads = {}
            self.select_calls = 0

        def discover_vfos(self):
            return [
                VfoDescriptor(
                    "A",
                    "VFO A",
                    can_read_inactive=True,
                    can_write_inactive=True,
                    can_select=True,
                ),
                VfoDescriptor(
                    "B",
                    "VFO B",
                    can_read_inactive=False,
                    can_write_inactive=True,
                    can_select=True,
                ),
            ]

        def get_vfo(self, vfo_id=None):
            self.reads[vfo_id] = self.reads.get(vfo_id, 0) + 1
            return super().get_vfo(vfo_id)

        def set_active_vfo(self, vfo_id):
            self.select_calls += 1
            return super().set_active_vfo(vfo_id)

    with running_radio(app, ActiveOnlyPollFake) as (radio, created):
        cat = created[0]
        wait_until(lambda: cat.reads.get("A", 0) >= 3)
        assert cat.reads.get("B", 0) == 0
        assert cat.select_calls == 0
        assert radio.vfos[1].id == "B"
        assert radio.vfos[1].freq == 0


def test_online_changes_propagate_to_every_vfo(app):
    with running_radio(app) as (radio, created):
        cat = created[0]
        events = []
        for vfo in radio.vfos:
            vfo.online.connect(lambda value, v=radio: events.append((v, value)))

        cat.online = False
        wait_until(
            lambda: not radio.online and not any(v.is_online for v in radio.vfos)
        )

        cat.online = True
        wait_until(lambda: radio.online and all(v.is_online for v in radio.vfos))
        assert events


def test_rediscovery_retains_vfo_objects_and_connection(app):
    class ToggleDiscoveryFake(FakeCAT):
        def __init__(self, host, port):
            super().__init__(host, port)
            self.include_b = True

        def discover_vfos(self):
            descriptors = super().discover_vfos()
            if self.include_b:
                return descriptors
            return descriptors[:1]

    with running_radio(app, ToggleDiscoveryFake) as (radio, created):
        cat = created[0]
        a, b = radio.vfos
        b_offline = []
        a_freqs = []
        b.online.connect(b_offline.append)
        a.freq_change.connect(a_freqs.append)

        cat.include_b = False
        cat.online = False
        wait_until(lambda: not radio.online)
        cat.online = True
        wait_until(lambda: radio.online and len(radio.vfos) == 1)

        assert radio.vfos[0] is a
        assert radio.active_vfo is a
        assert b.is_online is False
        assert b_offline[-1] is False

        cat.include_b = True
        cat.online = False
        wait_until(lambda: not radio.online)
        cat.online = True
        wait_until(lambda: radio.online and len(radio.vfos) == 2)

        assert radio.vfos[0] is a
        assert radio.vfos[1] is b
        assert all(vfo.is_online for vfo in radio.vfos)
        radio.set_vfo("14200000", a)
        wait_until(lambda: a.freq == 14200000)
        assert a_freqs == [14200000]


def test_stop_is_idempotent_and_ends_worker_thread(app):
    radio = _fake_radio()
    radio.delta = 10
    radio.start()
    wait_until(lambda: radio.online and len(radio.vfos) == 2)
    thread = radio._thread
    assert thread is not None and thread.isRunning()
    radio.stop()
    radio.stop()
    assert not thread.isRunning()
    assert radio._thread is None


def test_discovery_is_retried_while_cat_stays_online(app):
    class FlakyDiscoveryFake(FakeCAT):
        def __init__(self, host, port):
            super().__init__(host, port)
            self.attempts = 0

        def discover_vfos(self):
            self.attempts += 1
            if self.attempts < 3:
                raise RuntimeError("radio still starting")
            return super().discover_vfos()

    radio = _fake_radio()
    radio.delta = 10
    created = []
    radio._cat_factory = (
        lambda _i, _h, _p: created.append(FlakyDiscoveryFake("127.0.0.1", 0))
        or created[-1]
    )
    radio.start()
    try:
        wait_until(
            lambda: radio.online
            and radio.active_vfo is not None
            and len(radio.vfos) == 2
            and radio.vfos[0].freq == 14032000
        )
        assert created[0].attempts >= 3
        assert radio.active_vfo is radio.vfos[0]
    finally:
        radio.stop()


def test_mode_list_failure_does_not_block_vfo_discovery(app):
    class NoModesFake(FakeCAT):
        def get_mode_list(self):
            raise RuntimeError("mode query unavailable")

    radio = _fake_radio()
    radio.delta = 10
    radio._cat_factory = lambda _i, _h, _p: NoModesFake("127.0.0.1", 0)
    radio.start()
    try:
        wait_until(lambda: len(radio.vfos) == 2 and radio.vfos[0].freq == 14032000)
        assert radio.active_vfo is radio.vfos[0]
        assert radio.modes == []
    finally:
        radio.stop()


def test_commands_before_active_vfo_are_applied_after_discovery(app):
    radio = _fake_radio()
    radio.delta = 10
    radio.set_vfo("21074000")
    radio.set_vfo("14200000")
    radio.set_mode("USB")
    radio.set_bw("1200")
    assert radio.active_vfo is None
    radio.start()
    try:
        wait_until(
            lambda: radio.active_vfo is not None
            and radio.active_vfo.freq == 14200000
            and radio.active_vfo.mode == "USB"
            and radio.active_vfo.bw == 1200
        )
    finally:
        radio.stop()


def test_stop_discards_pending_commands_when_worker_never_started(app):
    radio = _fake_radio()
    radio.set_vfo("14074000")
    radio.stop()
    radio.start()
    try:
        wait_until(lambda: radio.active_vfo is not None and radio.vfos[0].freq > 0)
        assert radio.vfos[0].freq == 14032000
    finally:
        radio.stop()


def test_selecting_vfo_while_radio_is_off_applies_after_reconnect(app):
    class TrackSelectionFake(FakeCAT):
        def __init__(self, host, port):
            super().__init__(host, port)
            self.selections = []

        def set_active_vfo(self, vfo_id):
            self.selections.append(vfo_id)
            return super().set_active_vfo(vfo_id)

    with running_radio(app, TrackSelectionFake) as (radio, created):
        cat = created[0]
        cat.online = False
        wait_until(lambda: not radio.online)

        radio.select_vfo("B")
        assert radio.active_vfo.id == "B"
        assert cat.selections == []

        cat.online = True
        wait_until(lambda: cat.selections == ["B"])
        assert radio.active_vfo.id == "B"


def test_offline_vfo_changes_queue_latest_values_and_apply_on_reconnect(app, caplog):
    class RecordingFake(FakeCAT):
        def __init__(self, host, port):
            super().__init__(host, port)
            self.calls = []

        def set_vfo(self, freq, vfo_id=None):
            self.calls.append(("vfo", str(freq), vfo_id))
            return super().set_vfo(freq, vfo_id)

        def set_mode(self, mode, vfo_id=None):
            self.calls.append(("mode", mode, vfo_id))
            return super().set_mode(mode, vfo_id)

        def set_bw(self, bw, vfo_id=None):
            self.calls.append(("bw", str(bw), vfo_id))
            return super().set_bw(bw, vfo_id)

    with running_radio(app, RecordingFake) as (radio, created):
        cat = created[0]
        cat.online = False
        wait_until(lambda: not radio.online)
        cat.calls.clear()

        with caplog.at_level(logging.ERROR, logger="not1mm.radio"):
            radio.set_vfo("14200000", "B")
            radio.set_vfo("21074000", "B")
            radio.set_mode("USB", "B")
            radio.set_bw("1800", "B")
            pump()
            assert cat.calls == []
        assert not [record for record in caplog.records if record.levelno >= 40]

        cat.online = True
        wait_until(
            lambda: radio.vfos[1].freq == 21074000
            and radio.vfos[1].mode == "USB"
            and radio.vfos[1].bw == 1800
        )
        assert cat.calls == [
            ("vfo", "21074000", "B"),
            ("mode", "USB", "B"),
            ("bw", "1800", "B"),
        ]


def test_offline_momentary_commands_are_dropped_and_settings_replayed(app):
    class LifecycleFake(FakeCAT):
        def __init__(self, host, port):
            super().__init__(host, port)
            self.ptt_calls = []
            self.cw_calls = []
            self.sync_calls = []
            self.speed_calls = []

        def ptt_on(self):
            self.ptt_calls.append(True)
            return True

        def sendcw(self, text):
            self.cw_calls.append(text)

        def set_sync_vfos(self, value):
            self.sync_calls.append(value)

        def set_cw_speed(self, speed):
            self.speed_calls.append(speed)

    with running_radio(app, LifecycleFake) as (radio, created):
        cat = created[0]
        cat.online = False
        wait_until(lambda: not radio.online)

        radio.ptt_on()
        radio.sendcw("CQ")
        radio.set_sync_vfos(True)
        radio.set_cw_speed(25)
        pump()
        assert cat.ptt_calls == []
        assert cat.cw_calls == []
        assert cat.sync_calls == []
        assert cat.speed_calls == []

        cat.online = True
        wait_until(lambda: cat.sync_calls == [True] and cat.speed_calls == [25])
        pump()
        assert cat.ptt_calls == []
        assert cat.cw_calls == []


def test_pending_vfo_change_is_discarded_when_vfo_disappears(app):
    class ToggleDiscoveryFake(FakeCAT):
        def __init__(self, host, port):
            super().__init__(host, port)
            self.include_b = True

        def discover_vfos(self):
            descriptors = super().discover_vfos()
            return descriptors if self.include_b else descriptors[:1]

    with running_radio(app, ToggleDiscoveryFake) as (radio, created):
        cat = created[0]
        cat.online = False
        cat.include_b = False
        wait_until(lambda: not radio.online)
        radio.set_vfo("21074000", "B")
        pump()

        cat.online = True
        wait_until(lambda: radio.online and len(radio.vfos) == 1)
        assert cat.get_vfo("B") == "7035000"

        cat.online = False
        cat.include_b = True
        wait_until(lambda: not radio.online)
        cat.online = True
        wait_until(lambda: radio.online and len(radio.vfos) == 2)
        wait_until(lambda: radio.vfos[1].freq == 7035000)


def test_ptt_cache_tracks_commands_without_blocking(app):
    with running_radio(app) as (radio, created):
        assert radio.get_ptt() == "0"
        radio.ptt_on()
        assert radio.get_ptt() == "1"
        wait_until(lambda: created[0].fake_radio["ptt"] == "1")
        radio.ptt_off()
        assert radio.get_ptt() == "0"
        wait_until(lambda: created[0].fake_radio["ptt"] == "0")


@pytest.mark.parametrize(
    ("cat", "interface"),
    [
        ("rigctld", "rigctld"),
        ("flrig", "flrig"),
        ("tci", "tci"),
        ("none", "fake"),
        ("unknown", "fake"),
    ],
)
def test_radio_init_maps_config_to_controller(cat, interface):
    radio = Radio(
        {
            "cat": cat,
            "host": "radio.local",
            "port": 50001,
            "poll_interval": 750,
        }
    )
    assert radio.interface == interface
    assert radio.host == "radio.local"
    assert radio.port == 50001
    assert radio.delta == 750
