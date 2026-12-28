"""Radio polling worker and the GUI-thread radio/VFO model controller."""

from __future__ import annotations

import logging
from typing import Any

from PyQt6.QtCore import QObject, QThread, QTimer, pyqtSignal, pyqtSlot

from not1mm.lib.cat_fake import FakeCAT
from not1mm.lib.cat_flrig import FlrigCAT
from not1mm.lib.cat_rigctld import RigctldCAT
from not1mm.lib.cat_tci import TciCAT
from not1mm.lib.vfo import Vfo, VfoDescriptor

logger = logging.getLogger(__name__)

CW_MODES = ("CW", "CW-L", "CW-U", "CWR", "CW-R")
DATA_MODES = (
    "RTTY",
    "RTTY-R",
    "LSB-D",
    "USB-D",
    "AM-D",
    "FM-D",
    "FSK",
    "DIGI-U",
    "DIGI-L",
    "RTTYR",
    "PKTLSB",
    "PKTUSB",
)
PERSISTENT_CAT_CALLS = frozenset({"set_sync_vfos", "set_cw_speed"})


def make_cat(interface: str, host: str, port: int):
    """Create the CAT backend selected by the radio preferences."""
    if interface == "flrig":
        return FlrigCAT(host, port)
    if interface == "rigctld":
        return RigctldCAT(host, port)
    if interface == "tci":
        return TciCAT(host, port)
    return FakeCAT(host, port)


class RadioWorker(QObject):
    """Owns CAT and polls it inside the radio worker thread.

    Commands arrive as queued slot calls, so they execute in the same thread as
    the polling timer and cannot race with CAT access.
    """

    discovered = pyqtSignal(object)
    states = pyqtSignal(object)
    polled = pyqtSignal(bool)
    online_changed = pyqtSignal(bool)

    def __init__(
        self,
        interface: str,
        host: str,
        port: int,
        cat_factory=make_cat,
    ) -> None:
        super().__init__()
        self.interface = interface
        self.host = host
        self.port = port
        self.delta = 500
        self.cat = None
        self._cat_factory = cat_factory
        self._timer: QTimer | None = None
        self._descriptors: dict[str, VfoDescriptor] = {}
        self._active_vfo_id: str | None = None
        self._active_selection_pending = False
        self._online = False
        self._discovery_pending = True
        self._initialized = False
        self._shutting_down = False
        self._pending: list[tuple[Any, tuple]] = []
        self._pending_vfo: dict[tuple[str, str], Any] = {}
        self._pending_settings: dict[str, tuple] = {}

    @pyqtSlot()
    def initialize(self) -> None:
        """Create CAT, discover VFOs and start the poll timer."""
        if self._shutting_down:
            return
        try:
            self.cat = self._cat_factory(self.interface, self.host, self.port)
        except Exception:  # noqa: BLE001 - a failed backend must not kill the UI
            logger.exception("Unable to initialize CAT %s", self.interface)
            self.cat = None

        if self.cat is not None:
            self._discover()
            self._set_online(bool(getattr(self.cat, "online", False)), force=True)
            self._poll_once()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self.poll)
        self._timer.start(max(1, int(self.delta)))
        self._initialized = True
        pending, self._pending = self._pending, []
        for callback, args in pending:
            callback(*args)

    def _run_or_queue(self, callback, *args) -> None:
        if not self._initialized:
            self._pending.append((callback, args))
            return
        callback(*args)

    def _discover(self) -> bool:
        if self.cat is None:
            self._discovery_pending = True
            return False
        logger.debug("VFO discovery start on %s", self.interface)
        try:
            descriptors = list(self.cat.discover_vfos())
        except Exception:  # noqa: BLE001 - retry on a later poll
            logger.exception("Unable to discover VFOs on %s", self.interface)
            self._discovery_pending = True
            return False
        logger.debug(
            "VFO discovery descriptors=%r",
            [
                (
                    descriptor.id,
                    descriptor.label,
                    descriptor.can_read_inactive,
                    descriptor.can_write_inactive,
                    descriptor.can_select,
                )
                for descriptor in descriptors
            ],
        )
        if not descriptors:
            logger.debug("VFO discovery returned no VFOs; will retry")
            self._discovery_pending = True
            return False
        try:
            hardware_active = self.cat.get_active_vfo()
        except Exception:  # noqa: BLE001 - first discovered VFO remains usable
            logger.debug("Unable to read active VFO on %s", self.interface)
            hardware_active = descriptors[0].id
        logger.debug("VFO discovery hardware active=%r", hardware_active)
        try:
            modes = self.cat.get_mode_list()
        except Exception:  # noqa: BLE001 - modes are optional discovery data
            logger.debug("Unable to read mode list on %s", self.interface)
            modes = []
        if not isinstance(modes, (list, tuple)):
            modes = []
        ids = {descriptor.id for descriptor in descriptors}
        self._descriptors = {descriptor.id: descriptor for descriptor in descriptors}
        if self._active_vfo_id not in ids:
            if hardware_active in ids:
                self._active_vfo_id = hardware_active
            else:
                self._active_vfo_id = descriptors[0].id
        logger.debug(
            "VFO discovery complete ids=%r active=%r modes=%r",
            [descriptor.id for descriptor in descriptors],
            self._active_vfo_id,
            modes,
        )
        self._discovery_pending = False
        self.discovered.emit(
            {
                "descriptors": descriptors,
                "active": self._active_vfo_id,
                "modes": list(modes),
            }
        )
        self._apply_pending_commands()
        return True

    def _apply_pending_active_selection(self) -> None:
        if (
            not self._active_selection_pending
            or not self._online
            or self.cat is None
            or self._active_vfo_id is None
        ):
            return
        descriptor = self._descriptors.get(self._active_vfo_id)
        if descriptor is None:
            return
        if not descriptor.can_select:
            self._active_selection_pending = False
            return
        try:
            if self.cat.set_active_vfo(self._active_vfo_id):
                logger.debug(
                    "Applied pending active VFO selection=%r", self._active_vfo_id
                )
                self._active_selection_pending = False
            else:
                logger.debug(
                    "Active VFO selection=%r not accepted; will retry",
                    self._active_vfo_id,
                )
        except Exception:  # noqa: BLE001 - offline selections retry after reconnect
            logger.debug(
                "Unable to select %s while offline", self._active_vfo_id, exc_info=True
            )

    def _apply_pending_vfo_commands(self) -> None:
        if not self._online or self.cat is None:
            return
        for (vfo_id, kind), value in list(self._pending_vfo.items()):
            if vfo_id not in self._descriptors:
                self._pending_vfo.pop((vfo_id, kind), None)
                logger.debug("Discarding pending %s for missing VFO %r", kind, vfo_id)
                continue
            try:
                if kind == "vfo":
                    sent = self.cat.set_vfo(str(value), vfo_id)
                elif kind == "mode":
                    sent = self.cat.set_mode(value, vfo_id)
                else:
                    sent = self.cat.set_bw(str(value), vfo_id)
            except Exception:  # noqa: BLE001 - connection may have just dropped
                if not bool(getattr(self.cat, "online", False)):
                    logger.debug(
                        "Pending %s for %s deferred while offline",
                        kind,
                        vfo_id,
                        exc_info=True,
                    )
                    break
                logger.exception("Unable to apply pending %s on %s", kind, vfo_id)
                continue
            if sent:
                self._pending_vfo.pop((vfo_id, kind), None)
                state_key = "freq" if kind == "vfo" else kind
                self.states.emit({vfo_id: {state_key: str(value)}})
            elif not bool(getattr(self.cat, "online", False)):
                break
            else:
                self._pending_vfo.pop((vfo_id, kind), None)
                logger.debug(
                    "Discarding rejected pending %s=%r for %s", kind, value, vfo_id
                )

    def _apply_pending_settings(self) -> None:
        if not self._online or self.cat is None:
            return
        for name, args in list(self._pending_settings.items()):
            method = getattr(self.cat, name, None)
            if not callable(method):
                self._pending_settings.pop(name, None)
                continue
            try:
                method(*args)
            except Exception:  # noqa: BLE001
                if not bool(getattr(self.cat, "online", False)):
                    logger.debug(
                        "Pending %s deferred while offline", name, exc_info=True
                    )
                    break
                logger.exception("Unable to apply pending CAT command %s", name)
                self._pending_settings.pop(name, None)
                continue
            if bool(getattr(self.cat, "online", False)):
                self._pending_settings.pop(name, None)
            else:
                break

    def _apply_pending_commands(self) -> None:
        self._apply_pending_active_selection()
        self._apply_pending_vfo_commands()
        self._apply_pending_settings()

    def _set_online(self, online: bool, force: bool = False) -> None:
        online = bool(online)
        if not force and online == self._online:
            return
        self._online = online
        self.online_changed.emit(online)

    def _observe_online(self) -> None:
        if self.cat is None:
            return
        online = bool(getattr(self.cat, "online", False))
        if online != self._online:
            self._set_online(online)
            self._discovery_pending = True
            if online:
                self._discover()

    def _poll_once(self) -> None:
        if self.cat is None:
            self.polled.emit(False)
            return

        if not self._online:
            try:
                self.cat.reinit()
            except Exception:  # noqa: BLE001 - reinit failures mean still offline
                logger.debug("CAT reinitialise failed", exc_info=True)
            if bool(getattr(self.cat, "online", False)):
                self._set_online(True)
                self._discovery_pending = True
                self._discover()
            else:
                self._observe_online()
                self.polled.emit(False)
                return
        elif self._discovery_pending:
            self._discover()

        self._apply_pending_commands()

        targets = []
        if self._active_vfo_id is not None:
            targets.append(self._active_vfo_id)
        targets.extend(
            descriptor.id
            for descriptor in self._descriptors.values()
            if descriptor.can_read_inactive and descriptor.id != self._active_vfo_id
        )

        values = {}
        for vfo_id in targets:
            state = {}
            try:
                freq = self.cat.get_vfo(vfo_id)
                if freq:
                    try:
                        number = int(str(freq))
                    except (TypeError, ValueError):
                        logger.debug("Bad VFO data %s: %r", vfo_id, freq)
                    else:
                        if number >= 0:
                            state["freq"] = number
                mode = self.cat.get_mode(vfo_id)
                if mode:
                    state["mode"] = mode
                bw = self.cat.get_bw(vfo_id)
                if bw:
                    if str(bw) == "NONE":
                        bw = "0"
                    state["bw"] = bw
            except Exception:  # noqa: BLE001 - keep polling other VFOs
                logger.debug("Error polling VFO %s", vfo_id, exc_info=True)
                continue
            if state:
                values[vfo_id] = state

        if values:
            self.states.emit(values)
        self._observe_online()
        self.polled.emit(self._online)

    @pyqtSlot()
    def poll(self) -> None:
        """Poll CAT without switching the active VFO to read another one."""
        self._poll_once()

    @pyqtSlot(str, str)
    def tune(self, vfo_id: str, freq: str) -> None:
        self._run_or_queue(self._tune, vfo_id, freq)

    def _apply_vfo_setting(
        self, vfo_id: str, kind: str, value: Any, setter, state_key: str
    ) -> None:
        if self.cat is None or vfo_id not in self._descriptors:
            return
        key = (vfo_id, kind)
        if not self._online:
            self._pending_vfo[key] = value
            logger.debug("Queued offline %s=%r for VFO %s", kind, value, vfo_id)
            return
        try:
            sent = setter()
        except Exception:  # noqa: BLE001 - connection may have just dropped
            if not bool(getattr(self.cat, "online", False)):
                self._pending_vfo[key] = value
                logger.debug(
                    "Queued %s=%r for VFO %s after connection loss",
                    kind,
                    value,
                    vfo_id,
                    exc_info=True,
                )
            else:
                logger.exception("Unable to apply %s on %s", kind, vfo_id)
            self._observe_online()
            return
        if sent:
            self.states.emit({vfo_id: {state_key: str(value)}})
        elif not bool(getattr(self.cat, "online", False)):
            self._pending_vfo[key] = value
            logger.debug(
                "Queued %s=%r for VFO %s; CAT went offline", kind, value, vfo_id
            )
        else:
            logger.debug("CAT rejected %s=%r for VFO %s", kind, value, vfo_id)
        self._observe_online()

    def _tune(self, vfo_id: str, freq: str) -> None:
        self._apply_vfo_setting(
            vfo_id,
            "vfo",
            str(freq),
            lambda: self.cat.set_vfo(str(freq), vfo_id),
            "freq",
        )

    @pyqtSlot(str, str)
    def set_mode(self, vfo_id: str, mode: str) -> None:
        self._run_or_queue(self._set_mode, vfo_id, mode)

    def _set_mode(self, vfo_id: str, mode: str) -> None:
        self._apply_vfo_setting(
            vfo_id,
            "mode",
            mode,
            lambda: self.cat.set_mode(mode, vfo_id),
            "mode",
        )

    @pyqtSlot(str, str)
    def set_bw(self, vfo_id: str, bw: str) -> None:
        self._run_or_queue(self._set_bw, vfo_id, bw)

    def _set_bw(self, vfo_id: str, bw: str) -> None:
        self._apply_vfo_setting(
            vfo_id,
            "bw",
            str(bw),
            lambda: self.cat.set_bw(str(bw), vfo_id),
            "bw",
        )

    @pyqtSlot(str)
    def select_vfo(self, vfo_id: str) -> None:
        self._run_or_queue(self._select_vfo, vfo_id)

    def _select_vfo(self, vfo_id: str) -> None:
        if self.cat is None or vfo_id not in self._descriptors:
            return
        self._active_vfo_id = vfo_id
        descriptor = self._descriptors[vfo_id]
        if descriptor.can_select:
            self._active_selection_pending = True
            self._apply_pending_active_selection()
        else:
            self._active_selection_pending = False
        self._observe_online()
        self._poll_once()

    @pyqtSlot(str, object)
    def execute(self, name: str, args: object) -> None:
        self._run_or_queue(self._execute, name, args)

    def _execute(self, name: str, args: object) -> None:
        if self.cat is None:
            return
        method = getattr(self.cat, name, None)
        if not callable(method):
            return
        if name == "reinit":
            try:
                method(*args)
            except Exception:  # noqa: BLE001 - explicit reconnect attempt
                logger.debug("CAT reinitialise failed", exc_info=True)
            self._observe_online()
            return
        if not self._online:
            if name in PERSISTENT_CAT_CALLS:
                self._pending_settings[name] = args
                logger.debug("Queued offline CAT setting %s", name)
            else:
                logger.debug("Ignoring momentary CAT command %s while offline", name)
            return
        try:
            method(*args)
        except Exception:  # noqa: BLE001
            if not bool(getattr(self.cat, "online", False)):
                if name in PERSISTENT_CAT_CALLS:
                    self._pending_settings[name] = args
                    logger.debug(
                        "Queued CAT setting %s after connection loss",
                        name,
                        exc_info=True,
                    )
                else:
                    logger.debug(
                        "Dropped momentary CAT command %s after connection loss",
                        name,
                        exc_info=True,
                    )
            else:
                logger.exception("CAT command %s failed", name)
            self._observe_online()
            return
        if name in PERSISTENT_CAT_CALLS and not bool(
            getattr(self.cat, "online", False)
        ):
            self._pending_settings[name] = args
            logger.debug("Queued CAT setting %s; CAT went offline", name)
        self._observe_online()

    @pyqtSlot()
    def shutdown(self) -> None:
        """Stop polling, close backend-owned resources and exit the thread."""
        self._shutting_down = True
        if self._timer is not None:
            self._timer.stop()
        if self.cat is not None:
            close = getattr(self.cat, "close", None)
            if close is not None:
                try:
                    close()
                except Exception:  # noqa: BLE001
                    logger.exception("Unable to close CAT")
        QThread.currentThread().quit()


class Radio(QObject):
    """GUI-thread radio controller owning the discovered VFO models."""

    poll_callback = pyqtSignal(dict)
    active_vfo_changed = pyqtSignal(object, object)
    vfos_changed = pyqtSignal()

    _tune_requested = pyqtSignal(str, str)
    _mode_requested = pyqtSignal(str, str)
    _bw_requested = pyqtSignal(str, str)
    _select_requested = pyqtSignal(str)
    _call_requested = pyqtSignal(str, object)
    _shutdown_requested = pyqtSignal()

    vfoa = "14030000"
    mode = "CW"
    bw = "500"
    online = False
    modes = ""
    cw_list = list(CW_MODES)
    rtty_list = [
        "RTTY",
        "DIGI-L",
        "PKTLSB",
        "LSB-D",
    ]
    last_data_mode = "RTTY"
    last_cw_mode = "CW"
    last_ph_mode = "SSB"

    def __init__(
        self,
        entry: dict,
        *,
        cat_factory=make_cat,
    ) -> None:
        super().__init__()
        interface = {
            "rigctld": "rigctld",
            "flrig": "flrig",
            "tci": "tci",
            "none": "fake",
        }.get(str(entry.get("cat", "none")), "fake")
        host = str(entry.get("host") or "localhost")
        port = int(entry.get("port") or 0)
        self.interface = interface
        self.host = host
        self.port = port
        self.delta = int(entry.get("poll_interval") or 500)
        self.online = False
        self.vfos: list[Vfo] = []
        self.active_vfo: Vfo | None = None
        self.descriptors: dict[str, VfoDescriptor] = {}
        self.modes = []
        self._vfo_by_id: dict[str, Vfo] = {}
        self._known_vfos: dict[str, Vfo] = {}
        self._cat_factory = cat_factory
        self._worker: RadioWorker | None = None
        self._thread: QThread | None = None
        self._ptt = "0"
        self._pending_active: list[tuple[str, Any]] = []
        logger.debug("Using %s: %s %d", interface, host, port)

    def start(self) -> None:
        """Start the CAT worker and its polling timer."""
        if self._thread is not None and self._thread.isRunning():
            return
        thread = QThread()
        worker = RadioWorker(
            self.interface,
            self.host,
            self.port,
            cat_factory=self._cat_factory,
        )
        worker.delta = self.delta
        worker.moveToThread(thread)
        thread.started.connect(worker.initialize)
        worker.discovered.connect(self._on_discovered)
        worker.states.connect(self._on_states)
        worker.polled.connect(self._on_polled)
        worker.online_changed.connect(self._on_online)
        self._tune_requested.connect(worker.tune)
        self._mode_requested.connect(worker.set_mode)
        self._bw_requested.connect(worker.set_bw)
        self._select_requested.connect(worker.select_vfo)
        self._call_requested.connect(worker.execute)
        self._shutdown_requested.connect(worker.shutdown)
        thread.finished.connect(worker.deleteLater)
        self._worker = worker
        self._thread = thread
        thread.start()

    def stop(self) -> None:
        """Stop polling, close CAT and wait for the worker thread."""
        thread = self._thread
        if thread is None or not thread.isRunning():
            self._pending_active.clear()
            return
        self._shutdown_requested.emit()
        if not thread.wait(2000):
            logger.warning("Radio worker did not shut down in time")
            thread.quit()
            thread.wait(1000)
        self._worker = None
        self._thread = None
        self._pending_active.clear()

    @pyqtSlot(object)
    def _on_discovered(self, payload: object) -> None:
        descriptors = list(payload.get("descriptors", ()))
        logger.debug(
            "Radio discovered VFOs=%r active=%r",
            [(descriptor.id, descriptor.label) for descriptor in descriptors],
            payload.get("active"),
        )
        self.descriptors = {descriptor.id: descriptor for descriptor in descriptors}

        previous_ids = set(self._vfo_by_id)
        known = self._known_vfos
        new_by_id = {}
        vfos = []
        for descriptor in descriptors:
            vfo = known.get(descriptor.id)
            if vfo is None:
                vfo = Vfo(descriptor.id, descriptor.label)
            else:
                vfo.label = descriptor.label
            if vfo not in vfos:
                vfos.append(vfo)
            new_by_id[descriptor.id] = vfo
            known[descriptor.id] = vfo

        for vfo in vfos:
            vfo.update_state(online=self.online)
        for known_id, vfo in known.items():
            if known_id not in new_by_id:
                vfo.update_state(online=False)

        removed = sorted(
            known_id for known_id in previous_ids if known_id not in new_by_id
        )
        if removed:
            logger.debug("Radio VFOs removed=%r", removed)
        self.vfos[:] = vfos
        self._vfo_by_id = new_by_id
        self.modes = list(payload.get("modes", ()))
        for mode in self.modes:
            self._note_mode(mode)

        hardware_active = payload.get("active")
        if self.active_vfo is None or self.active_vfo not in vfos:
            target = new_by_id.get(hardware_active)
            if target is None and vfos:
                target = vfos[0]
            logger.debug(
                "Radio active VFO selection=%r hardware=%r",
                target.id if target else None,
                hardware_active,
            )
            self._set_active(target, command=False)
        self.vfos_changed.emit()

    def _note_mode(self, mode: str) -> None:
        if mode in DATA_MODES:
            self.last_data_mode = mode
        if mode in CW_MODES:
            self.last_cw_mode = mode

    @pyqtSlot(object)
    def _on_states(self, payload: object) -> None:
        for vfo_id, values in payload.items():
            vfo = self._vfo_by_id.get(vfo_id)
            if vfo is None:
                continue
            update = {}
            if "freq" in values:
                update["freq"] = values["freq"]
            if "mode" in values:
                update["mode"] = values["mode"]
                self._note_mode(values["mode"])
            if "bw" in values:
                update["bw"] = values["bw"]
            if update:
                vfo.update_state(**update)
                if vfo is self.active_vfo:
                    self.vfoa = str(vfo.freq)
                    self.mode = vfo.mode
                    self.bw = str(vfo.bw)

    @pyqtSlot(bool)
    def _on_online(self, online: bool) -> None:
        self.online = bool(online)
        for vfo in self.vfos:
            vfo.update_state(online=self.online)

    @pyqtSlot(bool)
    def _on_polled(self, online: bool) -> None:
        """Keep the old active-VFO dictionary callback working during migration."""
        active = self.active_vfo
        self.vfoa = str(active.freq) if active else ""
        self.mode = active.mode if active else ""
        self.bw = str(active.bw) if active else ""
        self.poll_callback.emit(
            {
                "vfoa": self.vfoa,
                "mode": self.mode,
                "bw": self.bw,
                "online": bool(online),
            }
        )

    def _resolve_vfo(self, vfo: Vfo | str | None) -> Vfo:
        if vfo is None:
            if self.active_vfo is None:
                raise KeyError("no active VFO")
            return self.active_vfo
        if isinstance(vfo, Vfo):
            if vfo.id not in self._vfo_by_id:
                raise KeyError(f"unknown VFO {vfo.id!r}")
            return self._vfo_by_id[vfo.id]
        try:
            return self._vfo_by_id[vfo]
        except KeyError:
            raise KeyError(f"unknown VFO {vfo!r}") from None

    def _set_active(self, vfo: Vfo | None, command: bool) -> None:
        old = self.active_vfo
        target = None if vfo is None else vfo
        if target is old:
            return
        self.active_vfo = target
        self.active_vfo_changed.emit(old, target)
        if command and target is not None:
            self._select_requested.emit(target.id)
        if target is not None and self._pending_active:
            pending, self._pending_active = self._pending_active, []
            for kind, value in pending:
                if kind == "vfo":
                    self._tune_requested.emit(target.id, str(value))
                elif kind == "mode":
                    self._mode_requested.emit(target.id, value)
                elif kind == "bw":
                    self._bw_requested.emit(target.id, str(value))

    def _queue_for_active(self, kind: str, value: Any) -> None:
        self._pending_active = [
            entry for entry in self._pending_active if entry[0] != kind
        ]
        self._pending_active.append((kind, value))

    def select_vfo(self, vfo: Vfo | str) -> None:
        """Select which VFO feeds the main input and active CAT target."""
        target = self._resolve_vfo(vfo)
        self._set_active(target, command=True)

    def set_vfo(self, vfo: Any, target: Vfo | str | None = None) -> None:
        """Tune a VFO without changing which one is active."""
        if target is None and self.active_vfo is None:
            self._queue_for_active("vfo", vfo)
            return
        resolved = self._resolve_vfo(target)
        self._tune_requested.emit(resolved.id, str(vfo))

    def set_mode(self, mode: str, target: Vfo | str | None = None) -> None:
        """Set a VFO's mode without changing which one is active."""
        if target is None and self.active_vfo is None:
            self._queue_for_active("mode", mode)
            return
        resolved = self._resolve_vfo(target)
        self._mode_requested.emit(resolved.id, mode)

    def set_bw(self, bw: Any, target: Vfo | str | None = None) -> None:
        """Set a VFO's bandwidth without changing which one is active."""
        if target is None and self.active_vfo is None:
            self._queue_for_active("bw", bw)
            return
        resolved = self._resolve_vfo(target)
        self._bw_requested.emit(resolved.id, str(bw))

    def _call_cat(self, name: str, *args) -> None:
        self._call_requested.emit(name, args)

    def sendvoicememory(self, memoryspot=1):
        """Queue a voice-memory command for the active VFO."""
        self._call_cat("sendvoicememory", memoryspot)

    def sendcw(self, texttosend):
        """Queue CW text for the radio keyer."""
        self._call_cat("sendcw", texttosend)

    def stopcw(self):
        """Queue a CW stop command."""
        self._call_cat("stopcw")

    def set_cw_speed(self, speed):
        """Queue a CW keyer speed change."""
        self._call_cat("set_cw_speed", speed)

    def set_cw_send(self, send: bool) -> None:
        """Queue the CW keyer send flag."""
        self._call_cat("set_cw_send", send)

    def set_sync_vfos(self, sync_vfos: bool) -> None:
        """Queue a VFO synchronisation toggle."""
        self._call_cat("set_sync_vfos", sync_vfos)

    def send_cat_string(self, cmdstr="") -> None:
        """Queue a raw CAT command."""
        self._call_cat("send_cat_string", cmdstr)

    def reinit(self) -> None:
        """Queue a CAT reinitialisation."""
        self._call_cat("reinit")

    def get_modes(self):
        """Get the cached list of modes supported by the radio."""
        return self.modes

    def get_last_data_mode(self):
        """Get the last used data mode."""
        return self.last_data_mode

    def ptt_on(self):
        self._ptt = "1"
        self._call_cat("ptt_on")

    def ptt_off(self):
        self._ptt = "0"
        self._call_cat("ptt_off")

    def get_ptt(self):
        """Return the last known PTT state.

        External changes are not polled here; commands through this object keep
        the value current without blocking the GUI thread on CAT.
        """
        return self._ptt
