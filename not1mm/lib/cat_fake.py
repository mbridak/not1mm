"""
K6GTE, CAT interface abstraction
Email: michael.bridak@gmail.com
GPL V3
"""

import logging

from not1mm.lib.cat_interface import CAT
from not1mm.lib.vfo import VfoDescriptor

if __name__ == "__main__":
    print("I'm not the program you are looking for.")

logger = logging.getLogger(__name__)


class FakeCAT(CAT):
    """CAT control fake radio for testing without a real rig"""

    def __init__(self, host: str, port: int) -> None:
        """
        Computer Aided Transceiver abstraction class.
        Offers a normalized interface; this is the "fake" class.

        Takes 2 inputs to setup the class.

        A string defining the host, example: 'localhost' or '127.0.0.1'

        An integer defining the network port used.
        Commonly 12345 for flrig, or 4532 for rigctld.

        A variable 'online' is always True.
        """
        super().__init__(host, port)
        self.interface = "fake"
        self.online = True
        self.active_vfo_id = "A"
        self.vfo_states = {
            "A": {"vfo": "14032000", "mode": "CW", "bw": "500"},
            "B": {"vfo": "7035000", "mode": "LSB", "bw": "2400"},
        }
        # Legacy active-VFO fields.  Keep in sync for callers that inspect
        # fake_radio directly.
        self.fake_radio = {
            "vfo": self.vfo_states["A"]["vfo"],
            "mode": self.vfo_states["A"]["mode"],
            "bw": self.vfo_states["A"]["bw"],
            "power": "100",
            "modes": ["CW", "USB", "LSB", "RTTY"],
            "ptt": "0",
        }
        logger.debug("Using Fake Rig")

    def discover_vfos(self) -> list[VfoDescriptor]:
        """Both fake VFOs can be read, written and selected directly."""
        return [
            VfoDescriptor(
                vfo_id,
                f"VFO {vfo_id}",
                can_read_inactive=True,
                can_write_inactive=True,
                can_select=True,
            )
            for vfo_id in self.vfo_states
        ]

    def get_active_vfo(self) -> str:
        """Get the selected fake VFO."""
        return self.active_vfo_id

    def set_active_vfo(self, vfo_id: str) -> bool:
        """Select a fake VFO without changing either VFO's state."""
        self._vfo_state(vfo_id)
        self.active_vfo_id = vfo_id
        self._sync_active_view()
        return True

    def _vfo_state(self, vfo_id: str | None = None) -> dict:
        target = self.active_vfo_id if vfo_id is None else vfo_id
        if target not in self.vfo_states:
            raise KeyError(f"unsupported VFO {target!r}")
        return self.vfo_states[target]

    def _sync_active_view(self) -> None:
        state = self.vfo_states[self.active_vfo_id]
        self.fake_radio["vfo"] = state["vfo"]
        self.fake_radio["mode"] = state["mode"]
        self.fake_radio["bw"] = state["bw"]

    def get_vfo(self, vfo_id: str | None = None) -> str:
        """Poll one fake VFO, defaulting to the active one."""
        return self._vfo_state(vfo_id).get("vfo", "")

    def get_mode(self, vfo_id: str | None = None) -> str:
        """Return one fake VFO's mode, defaulting to the active one."""
        return self._vfo_state(vfo_id).get("mode", "")

    def get_bw(self, vfo_id: str | None = None):
        """Get one fake VFO's bandwidth, defaulting to the active one."""
        return self._vfo_state(vfo_id).get("bw", "")

    def get_power(self):
        """Get power level from rig"""
        return self.fake_radio.get("power", "100")

    def get_ptt(self):
        return self.fake_radio.get("ptt", "0")

    def get_mode_list(self):
        "Get a list of modes supported by the radio"
        return self.fake_radio.get("modes")

    def set_vfo(self, freq: str, vfo_id: str | None = None) -> bool:
        target = self.active_vfo_id if vfo_id is None else vfo_id
        self._vfo_state(target)["vfo"] = str(freq)
        if target == self.active_vfo_id:
            self._sync_active_view()
        return True

    def set_mode(self, mode: str, vfo_id: str | None = None) -> bool:
        """Set one fake VFO's mode, defaulting to the active one."""
        target = self.active_vfo_id if vfo_id is None else vfo_id
        self._vfo_state(target)["mode"] = mode
        if target == self.active_vfo_id:
            self._sync_active_view()
        return True

    def set_bw(self, bw, vfo_id: str | None = None) -> bool:
        """Set one fake VFO's bandwidth, defaulting to the active one."""
        target = self.active_vfo_id if vfo_id is None else vfo_id
        self._vfo_state(target)["bw"] = str(bw)
        if target == self.active_vfo_id:
            self._sync_active_view()
        return True

    def set_power(self, power):
        """Sets the radios power"""
        self.fake_radio["power"] = str(power)
        return True

    def ptt_on(self):
        """turn ptt on/off"""
        self.fake_radio["ptt"] = "1"
        return True

    def ptt_off(self):
        """turn ptt on/off"""
        self.fake_radio["ptt"] = "0"
        return True
