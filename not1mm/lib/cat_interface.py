"""
K6GTE, CAT interface abstraction
Email: michael.bridak@gmail.com
GPL V3
"""

import logging

from not1mm.lib.vfo import VfoDescriptor

if __name__ == "__main__":
    print("I'm not the program you are looking for.")

logger = logging.getLogger(__name__)

# The logical VFO exposed by backends that do not support VFO discovery.
DEFAULT_VFO_ID = "A"


class CAT:
    """CAT control base class"""

    def __init__(self, host: str, port: int) -> None:
        """
        Computer Aided Transceiver abstraction class.
        Offers a normalized interface; this is the base class.

        Takes 2 inputs to setup the class.

        A string defining the host, example: 'localhost' or '127.0.0.1'

        An integer defining the network port used.
        Commonly 12345 for flrig, or 4532 for rigctld.

        Exposed methods are:

        reinit()
        discover_vfos() get_active_vfo() set_active_vfo()
        get_vfo() set_vfo()
        get_mode() set_mode()
        get_bw() set_bw()
        get_power() set_power()
        get_ptt() ptt_on() ptt_off()
        sendcw() stopcw() set_cw_speed() set_cw_send()

        Frequency, mode and bandwidth methods accept an optional VFO ID.
        Passing no ID operates on the rig's active VFO.  Backends that cannot
        discover VFOs expose one logical VFO named DEFAULT_VFO_ID.

        A variable 'online' is set to True if no error was encountered,
        otherwise False.
        """
        self.interface = ""
        self.host = host
        self.port = port
        self.online = False

    def reinit(self):
        """reinitialise rigctl"""

    def discover_vfos(self) -> list[VfoDescriptor]:
        """The VFOs this backend can address.

        Backends with real discovery override this.  The fallback exposes the
        active VFO as one logical VFO without inactive capabilities.
        """
        return [
            VfoDescriptor(
                DEFAULT_VFO_ID,
                "VFO A",
                can_read_inactive=False,
                can_write_inactive=False,
                can_select=False,
            )
        ]

    def get_active_vfo(self) -> str:
        """The normalized ID of the rig's selected VFO."""
        return DEFAULT_VFO_ID

    def set_active_vfo(self, vfo_id: str) -> bool:
        """Select the rig's active VFO, if the backend supports it."""
        return False

    def _validate_target(self, vfo_id: str | None = None) -> str:
        """Resolve an optional target for a backend without discovery."""
        active = self.get_active_vfo()
        if vfo_id is not None and vfo_id != active:
            raise KeyError(f"unsupported VFO {vfo_id!r}")
        return active

    def sendvoicememory(self, memoryspot=1):
        """..."""

    def sendcw(self, texttosend):
        """..."""

    def stopcw(self):
        """..."""

    def set_cw_speed(self, speed: int) -> None:
        """Set the CW speed in wpm"""

    def set_cw_send(self, send: bool) -> None:
        """Enable or disable the radio's CW keyer send flag."""

    def get_vfo(self, vfo_id: str | None = None) -> str:
        """Poll the VFO frequency, defaulting to the active VFO."""

    def get_mode(self, vfo_id: str | None = None) -> str:
        """Return the VFO mode, defaulting to the active VFO."""

    def get_bw(self, vfo_id: str | None = None):
        """Get the VFO bandwidth, defaulting to the active VFO."""

    def set_bw(self, bw, vfo_id: str | None = None) -> bool:
        """Set the VFO bandwidth when supported."""
        return False

    def get_power(self):
        """Get power level from rig"""

    def get_ptt(self):
        """Get PTT state"""

    def get_mode_list(self):
        "Get a list of modes supported by the radio"

    def set_vfo(self, freq: str, vfo_id: str | None = None):
        """Set the VFO frequency, defaulting to the active VFO."""

    def set_sync_vfos(self, sync_vfos: bool) -> bool:
        """Turn Sync VFOs on/off"""

    def set_mode(self, mode: str, vfo_id: str | None = None) -> bool:
        """Set the VFO mode, defaulting to the active VFO."""

    def set_power(self, power):
        """Sets the radios power"""

    def ptt_on(self):
        """turn ptt on/off"""

    def ptt_off(self):
        """turn ptt on/off"""

    def send_cat_string(self, cmdstr=""):
        """send a raw cat string to radio"""

    @staticmethod
    def _parse_cat_command(cmdstr: str) -> tuple[str, bool, bool]:
        """Normalize an `RI:` macro payload into the form each CAT backend expects.

        Returns (cmd, ishex, ok):
        - cmd == "" and ok is True  -> whitespace input, nothing to send
        - ok is False                   -> malformed; caller drops and logs
        - ok is True, ishex is True     -> cmd holds hex bytes, space-delimited,
                                           upper-case, every 3rd char is a space
        - ok is True, ishex is False    -> cmd is ASCII text, returned as-is
        """
        cmdstr = cmdstr.strip()
        if not cmdstr:
            return "", False, True

        ishex = any(tok in cmdstr for tok in (" ", " x", " X", "\\"))
        if not ishex:
            return cmdstr, False, True

        cmd = cmdstr.replace("x", "").replace("X", "").replace("\\", "").upper()
        if any(c not in "0123456789ABCDEF " for c in cmd):
            logger.error("Bad char in RI: command string: [%s]", cmdstr)
            return "", True, False
        for i in range(2, len(cmd), 3):
            if cmd[i] != " ":
                logger.error("Bad delimiters in RI: cmd string: [%s]", cmdstr)
                return "", True, False
        return cmd, True, True
