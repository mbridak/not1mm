"""Per-VFO receiver state model for the radio abstraction."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from PyQt6.QtCore import QObject, pyqtSignal

from not1mm.lib.ham_utility import get_logged_band, getband

_UNSET = object()


@dataclass(frozen=True, slots=True)
class VfoDescriptor:
    """What a CAT backend discovered about one controllable VFO."""

    id: str
    label: str
    can_read_inactive: bool = False
    can_write_inactive: bool = False
    can_select: bool = True


class Vfo(QObject):
    """The receiver state of one VFO.

    The model is radio-independent: it does not know how to talk to CAT.
    Frequency, mode, bandwidth and online state are updated together through
    :meth:`update_state`, so every signal observes a consistent snapshot.
    """

    freq_change = pyqtSignal(int)
    band_change = pyqtSignal(str)
    mode_change = pyqtSignal(str)
    bw_change = pyqtSignal(int)
    online = pyqtSignal(bool)

    def __init__(
        self,
        vfo_id: str,
        label: str | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        vfo_id = str(vfo_id).strip()
        if not vfo_id:
            raise ValueError("a VFO needs a non-empty id")
        self.id = vfo_id
        self.label = str(label or vfo_id)
        self._freq = 0
        self._mode = ""
        self._bw = 0
        self._online = False
        self._band = getband("0")
        self._logged_band = get_logged_band("0")

    @property
    def freq(self) -> int:
        """Frequency in Hz."""
        return self._freq

    @property
    def mode(self) -> str:
        """Raw mode reported by CAT."""
        return self._mode

    @property
    def bw(self) -> int:
        """Bandwidth in Hz."""
        return self._bw

    @property
    def bandwidth(self) -> int:
        """Alias for :attr:`bw`."""
        return self._bw

    @property
    def band(self) -> str:
        """ADIF band name derived from the frequency, or empty if unknown."""
        return self._band

    @property
    def logged_band(self) -> str:
        """Canonical DXLOG band value derived from the frequency."""
        return self._logged_band

    @property
    def is_online(self) -> bool:
        """Whether the radio connection is available."""
        return self._online

    def update_state(
        self,
        *,
        freq: Any = _UNSET,
        mode: Any = _UNSET,
        bw: Any = _UNSET,
        online: Any = _UNSET,
    ) -> None:
        """Apply changed values atomically and notify subscribers.

        Validate and derive everything before mutating, then emit signals only
        for fields that actually changed.
        """
        new_freq = self._freq
        new_band = self._band
        new_logged_band = self._logged_band
        if freq is not _UNSET:
            new_freq = _non_negative_int(freq, "frequency")
            new_band = getband(str(new_freq))
            new_logged_band = get_logged_band(str(new_freq))

        new_mode = self._mode if mode is _UNSET else str(mode or "").strip()
        new_bw = self._bw if bw is _UNSET else _non_negative_int(bw, "bandwidth")
        new_online = self._online if online is _UNSET else bool(online)

        freq_changed = new_freq != self._freq
        band_changed = new_band != self._band
        mode_changed = new_mode != self._mode
        bw_changed = new_bw != self._bw
        online_changed = new_online != self._online

        self._freq = new_freq
        self._band = new_band
        self._logged_band = new_logged_band
        self._mode = new_mode
        self._bw = new_bw
        self._online = new_online

        if freq_changed:
            self.freq_change.emit(new_freq)
        if band_changed:
            self.band_change.emit(new_band)
        if mode_changed:
            self.mode_change.emit(new_mode)
        if bw_changed:
            self.bw_change.emit(new_bw)
        if online_changed:
            self.online.emit(new_online)

    # -- Legacy radio_state mapping facade ---------------------------------
    # Kept for code that has not moved to the model yet.  Writes update this
    # VFO and emit its signals, but never issue radio commands.

    def __getitem__(self, key: str) -> Any:
        if key in ("vfoa", "freq"):
            return self._freq
        if key == "mode":
            return self._mode
        if key == "bw":
            return self._bw
        if key == "band":
            return self._band
        if key == "logged_band":
            return self._logged_band
        if key == "online":
            return self._online
        raise KeyError(key)

    def get(self, key: str, default: Any = None) -> Any:
        """Dictionary-style get for transition callers."""
        try:
            return self[key]
        except KeyError:
            return default

    def __contains__(self, key: object) -> bool:
        return key in ("vfoa", "freq", "mode", "bw", "band", "logged_band", "online")

    def __setitem__(self, key: str, value: Any) -> None:
        if key in ("vfoa", "freq"):
            self.update_state(freq=value)
        elif key == "mode":
            self.update_state(mode=value)
        elif key == "bw":
            self.update_state(bw=value)
        elif key == "online":
            self.update_state(online=value)
        elif key in ("band", "logged_band"):
            # Derived from frequency and therefore not independently writable.
            return
        else:
            raise KeyError(key)


def _non_negative_int(value: Any, name: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a non-negative integer")
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a non-negative integer") from exc
    if number < 0 or (isinstance(value, float) and not value.is_integer()):
        raise ValueError(f"{name} must be a non-negative integer")
    return number
