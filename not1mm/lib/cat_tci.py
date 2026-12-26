"""
K6GTE, CAT interface abstraction
Email: michael.bridak@gmail.com
GPL V3

TCI backend, for SDRs such as AetherSDR and ExpertSDR.

Unlike flrig and rigctld, nothing here queries the radio. TCI pushes state
changes and TCIClient caches them, so the getters are cache reads: instant,
non-blocking, and fresher than a poll would be.
"""

import logging

from not1mm.lib.cat_interface import CAT
from not1mm.lib.tci_client import TCIClient
from not1mm.lib.tci_protocol import build_command, not1mm_mode_to_tci
from not1mm.lib.vfo import VfoDescriptor

if __name__ == "__main__":
    print("I'm not the program you are looking for.")

logger = logging.getLogger(__name__)

# Long enough for a local SDR's handshake, short enough not to stall startup.
READY_TIMEOUT_MS = 1500


class TciCAT(CAT):
    """CAT control via the TCI protocol"""

    def __init__(self, host: str, port: int) -> None:
        """
        Computer Aided Transceiver abstraction class.
        Offers a normalized interface; this is the TCI class.

        Takes 2 inputs to setup the class.

        A string defining the host, example: 'localhost' or '127.0.0.1'

        An integer defining the network port used. Commonly 50001 for TCI.

        A variable 'online' is set to True once the TCI server completes its
        handshake, otherwise False.
        """
        super().__init__(host, port)
        self.interface = "tci"
        self.client = TCIClient(host, port)
        # Radio.__init__ reads get_mode_list() immediately, so give the
        # handshake a moment to land before returning.
        self.client.wait_for_ready(READY_TIMEOUT_MS)

    @property
    def online(self) -> bool:
        """True once the TCI server has completed its handshake.

        Reads straight through to the transport rather than caching, so a
        server that dies is reflected immediately instead of only after the
        next getter call happens to refresh a stale flag.
        """
        return self.client.online

    @online.setter
    def online(self, _value: bool) -> None:
        """No-op: CAT.__init__ does `self.online = False`, which would raise
        against a read-only property. Swallow that one assignment; `online`
        itself always reads through to the client."""

    def _trx_count(self) -> int:
        getter = getattr(self.client, "get_trx_count", None)
        if callable(getter):
            return getter()
        try:
            return max(1, int(self.client.get("trx_count", 1)))
        except (TypeError, ValueError):
            return 1

    @staticmethod
    def _channel_letter(channel: int) -> str:
        return chr(ord("A") + channel) if 0 <= channel < 26 else str(channel)

    def discover_vfos(self) -> list[VfoDescriptor]:
        """Both VFO channels of every transceiver announced by the server."""
        count = self._trx_count()
        descriptors = []
        for trx in range(count):
            for channel in (0, 1):
                letter = self._channel_letter(channel)
                label = f"VFO {letter}" if trx == 0 else f"TRX {trx + 1} VFO {letter}"
                descriptors.append(
                    VfoDescriptor(
                        f"{trx}:{channel}",
                        label,
                        can_read_inactive=True,
                        can_write_inactive=True,
                        can_select=False,
                    )
                )
        logger.debug(
            "TCI VFO discovery trx_count=%r descriptors=%r",
            count,
            [(descriptor.id, descriptor.label) for descriptor in descriptors],
        )
        return descriptors

    def get_active_vfo(self) -> str:
        """TCI has no active-VFO selector; receive VFO A of TRX 1 is primary."""
        return "0:0"

    def _resolve_vfo(self, vfo_id: str | None = None) -> tuple[int, int]:
        if vfo_id is None:
            vfo_id = self.get_active_vfo()
        try:
            trx_text, channel_text = str(vfo_id).split(":", 1)
            trx, channel = int(trx_text), int(channel_text)
        except (TypeError, ValueError):
            raise KeyError(f"unsupported VFO {vfo_id!r}") from None
        if not (0 <= trx < self._trx_count() and channel in (0, 1)):
            raise KeyError(f"unsupported VFO {vfo_id!r}")
        return trx, channel

    def _validate_target(self, vfo_id: str | None = None) -> str:
        trx, channel = self._resolve_vfo(vfo_id)
        return f"{trx}:{channel}"

    def set_active_vfo(self, vfo_id: str) -> bool:
        self._resolve_vfo(vfo_id)
        return False

    # ---- getters ----
    # Offline returns "" rather than cached values: Radio only overwrites on a
    # truthy result, so "" holds the last known reading and reports offline.
    # Returning stale cache would paint a dead radio as live.

    def _cached_vfo(self, trx: int, channel: int) -> str:
        getter = getattr(self.client, "get_vfo", None)
        if callable(getter):
            return getter(trx, channel)
        if trx == 0 and channel == 0:
            return self.client.get("vfo", "")
        return ""

    def _cached_mode(self, trx: int) -> str:
        getter = getattr(self.client, "get_mode", None)
        if callable(getter):
            return getter(trx)
        if trx == 0:
            return self.client.get("mode", "")
        return ""

    def _cached_bw(self, trx: int) -> str:
        getter = getattr(self.client, "get_bw", None)
        if callable(getter):
            return getter(trx)
        if trx == 0:
            return self.client.get("bw", "")
        return ""

    def get_vfo(self, vfo_id: str | None = None) -> str:
        """Poll one VFO channel, defaulting to TRX 1 VFO A."""
        trx, channel = self._resolve_vfo(vfo_id)
        if not self.online:
            return ""
        return self._cached_vfo(trx, channel)

    def get_mode(self, vfo_id: str | None = None) -> str:
        """Return the modulation of the targeted VFO's transceiver."""
        trx, _channel = self._resolve_vfo(vfo_id)
        if not self.online:
            return ""
        return self._cached_mode(trx)

    def get_bw(self, vfo_id: str | None = None) -> str:
        """Return the filter width of the targeted VFO's transceiver."""
        trx, _channel = self._resolve_vfo(vfo_id)
        if not self.online:
            return ""
        return self._cached_bw(trx)

    def get_ptt(self) -> str:
        """Get PTT state"""
        if not self.online:
            return "0"
        getter = getattr(self.client, "get_ptt", None)
        if callable(getter):
            return getter(0)
        return self.client.get("ptt", "0")

    def get_mode_list(self) -> list:
        """Get a list of modes supported by the radio.

        Served even while offline: it is a device capability captured at
        handshake, and Radio caches it once at construction.
        """
        return self.client.get("modes", [])

    # ---- setters ----

    def set_vfo(self, freq: str, vfo_id: str | None = None) -> bool:
        """Set the selected or targeted VFO channel frequency."""
        trx, channel = self._resolve_vfo(vfo_id)
        if not self.online:
            return False
        self.client.send(build_command("vfo", trx, channel, str(freq)))
        return True

    def set_mode(self, mode: str, vfo_id: str | None = None) -> bool:
        """Set the modulation of the targeted VFO's transceiver."""
        trx, _channel = self._resolve_vfo(vfo_id)
        if not self.online:
            return False
        self.client.send(build_command("modulation", trx, not1mm_mode_to_tci(mode)))
        return True

    def ptt_on(self) -> bool:
        """turn ptt on"""
        if not self.online:
            return False
        self.client.send(build_command("trx", 0, "true"))
        return True

    def ptt_off(self) -> bool:
        """turn ptt off"""
        if not self.online:
            return False
        self.client.send(build_command("trx", 0, "false"))
        return True

    # ---- CW, reached via the existing "CW via CAT" option (cwtype == 3) ----

    def sendcw(self, texttosend) -> None:
        """Send CW text through the radio's keyer"""
        if not self.online:
            return
        # self.client.send(build_command("cw_msg", 0, "", "", texttosend))
        self.client.send(build_command("cw_macros", 0, texttosend))

    def stopcw(self) -> None:
        """Abort CW transmission"""
        if not self.online:
            return
        self.client.send(build_command("cw_terminate"))
        self.client.send(build_command("cw_macros_stop"))

    def set_cw_speed(self, speed: int) -> None:
        """Set the CW speed in wpm"""
        if not self.online:
            return
        self.client.send(build_command("cw_macros_speed", int(speed)))

    def close(self) -> None:
        """Shut down the transport thread. Radio.run() calls this on exit."""
        self.client.close()
