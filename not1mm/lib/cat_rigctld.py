"""
K6GTE, CAT interface abstraction
Email: michael.bridak@gmail.com
GPL V3
"""

import logging
import socket
import threading

from not1mm.lib.cat_interface import CAT
from not1mm.lib.vfo import VfoDescriptor

if __name__ == "__main__":
    print("I'm not the program you are looking for.")

logger = logging.getLogger(__name__)


class RigctldCAT(CAT):
    """CAT control via rigctld"""

    def __init__(self, host: str, port: int) -> None:
        """
        Computer Aided Transceiver abstraction class.
        Offers a normalized interface; this is the rigctld class.

        Takes 2 inputs to setup the class.

        A string defining the host, example: 'localhost' or '127.0.0.1'

        An integer defining the network port used.
        Commonly 4532 for rigctld.

        A variable 'online' is set to True if no error was encountered,
        otherwise False.
        """
        super().__init__(host, port)
        self.rigctrlsocket = None
        self._sock_lock = threading.RLock()  # reentrant (same thread can reacquire)
        self.rigctld_bw = "0"
        self.rigctld_bw_by_vfo: dict[str, str] = {}
        self.interface = "rigctld"
        self.sync_vfos = False
        self.current_vfo = "VFOA"
        self._vfo_descriptors: list[VfoDescriptor] = []
        self.reinit()

    def is_floatable(self, thing_to_test):
        try:
            float(thing_to_test)
            return True
        except ValueError:
            return False

    def reinit(self):
        """initialise rigctld

        This routine is called whenever the rig is initialized (startup,
        settings changed), and each rigctld_command() call will use it when the
        connection was lost in flight.

        Rigctld is set into "VFO mode" which requires a VFO argument in most
        commands ("f VFOA 1810000"). The advantage is this lets us get/set the
        inactive VFO without flickering the display.
        """
        try:
            logger.debug("Connecting to rigctrld %s %d", self.host, self.port)
            self.rigctrlsocket = socket.socket()
            self.rigctrlsocket.settimeout(1.0)
            self.rigctrlsocket.connect((self.host, self.port))
            logger.debug("Connected to rigctrld")
            self.online = True
        except (
            ConnectionRefusedError,
            TimeoutError,
            OSError,
            socket.gaierror,
        ) as exception:
            self.rigctrlsocket = None
            self.online = False
            logger.info("%s", f"{exception}")
        # turn on "VFO mode" so we can set/get VFO A/B directly (no automatic reinit here to avoid loop)
        self.rigctld_command("\\set_vfo_opt 1", auto_reinit=False)

    def rigctld_command(self, command: str, prefix="+", auto_reinit=True) -> str:
        """Send a command to rigctld and return the reply.

        The reply is expected to end with "RPRT N" which is guaranteed in the
        extended response protocol (prefix="+").
        """
        with self._sock_lock:  # protect against other threads sending commands
            if (
                not self.online
                or self.rigctrlsocket is None
                or not hasattr(self.rigctrlsocket, "send")
            ) and auto_reinit:
                self.reinit()
            if not self.online:
                return ""
            try:
                # self.drain_socket()
                logger.debug(f">{prefix}{command}")
                self.rigctrlsocket.send(bytes(prefix + command + "\n", "utf-8"))
                report = ""
                while "RPRT" not in report:  # read until we get "RPRT X" from rigctld
                    thegrab = self.rigctrlsocket.recv(1024).decode()
                    if thegrab == "":  # socket closed
                        break
                    report += thegrab
                logger.debug(f"<{report}")
                return report
            except (TimeoutError, OSError, UnicodeDecodeError) as exception:
                self.online = False
                logger.info("%s", f"{exception}")
                self.rigctrlsocket = None
        return ""

    def drain_socket(self):
        orig_timeout = self.rigctrlsocket.gettimeout()
        self.rigctrlsocket.settimeout(0.001)
        try:
            while True:
                _ = self.rigctrlsocket.recv(4096)
        except TimeoutError:
            pass
        finally:
            self.rigctrlsocket.settimeout(orig_timeout)

    def rigctld_parse(self, report: str) -> dict:
        """Parse a extended response protocol message (prefix +) into fields.

        +\\get_vfo_list
        get_vfo_list: currVFO
        VFOs: Sub Main MEM
        RPRT 0

        -> {"get_vfo_list": "currVFO", "VFOs": "Sub Main MEM"}

        +l VFOA RFPOWER
        get_level: VFOA:RFPOWER
        1
        RPRT 0

        If a line does not have a label, it is stored as "line":

        -> {"get_level": "VFOA:RFPOWER", "line": "1"}
        """

        fields = {}
        for line in report.splitlines():
            if ": " in line:
                k, _, v = line.partition(": ")
                fields[k] = v
            elif line.startswith("RPRT "):
                k, _, v = line.partition(" ")
                fields["RPRT"] = v
            else:  # some response parts don't have labels
                fields["line"] = line
        logger.debug(f"{fields}")
        return fields

    @staticmethod
    def _vfo_order(native: str) -> tuple:
        """Order Main/Sub first without changing the rigctld token itself."""
        folded = native.upper()
        if folded == "MAIN":
            return (0, native)
        if folded == "SUB":
            return (1, native)
        if folded.startswith("VFO") and len(native) > 3:
            return (2, folded[3:], native)
        return (3, folded, native)

    def _get_active_vfo(self) -> str:
        """Get the currently selected VFO name from rigctld."""
        raw = self.rigctld_command("v")
        report = self.rigctld_parse(raw)
        logger.debug("rigctld active VFO reply=%r fields=%r", raw, report)
        candidate = (
            report.get("VFO") or report.get("get_vfo") or report.get("line", "")
        ).strip()
        if candidate and candidate.isprintable():
            self.current_vfo = candidate
        else:
            logger.debug("rigctld ignoring non-printable active VFO %r", candidate)
        logger.debug("rigctld active VFO selected=%r", self.current_vfo)
        return self.current_vfo

    def discover_vfos(self) -> list[VfoDescriptor]:
        """Discover the VFO names the rig exposes to rigctld VFO mode.

        Rigctld/Hamlib VFO names are case-sensitive command arguments, so
        keep every token exactly as returned (for example ``Main`` and
        ``Sub``) and use it as the VFO ID, label and CAT argument.
        """
        raw = self.rigctld_command("\\get_vfo_list")
        report = self.rigctld_parse(raw)
        logger.debug("rigctld VFO discovery reply=%r fields=%r", raw, report)
        entries: list[str] = []
        seen: set[str] = set()
        for token in report.get("VFOs", "").split():
            name = token.strip()
            if not name:
                continue
            if not name.isprintable():
                logger.debug("rigctld ignoring non-printable VFO token=%r", token)
                continue
            if name in seen:
                logger.debug("rigctld ignoring duplicate VFO token=%r", token)
                continue
            seen.add(name)
            entries.append(name)

        active = self._get_active_vfo()
        if not entries:
            name = active.strip()
            if name and name.isprintable():
                entries.append(name)

        entries.sort(key=self._vfo_order)
        logger.debug(
            "rigctld VFO discovery accepted=%r active=%r",
            entries,
            active,
        )

        descriptors = []
        for vfo_id in entries:
            writable = vfo_id != "MEM"
            descriptors.append(
                VfoDescriptor(
                    vfo_id,
                    vfo_id,
                    can_read_inactive=True,
                    can_write_inactive=writable,
                    can_select=writable,
                )
            )
        self._vfo_descriptors = descriptors
        return descriptors

    def _ensure_discovered(self) -> None:
        if not self._vfo_descriptors:
            self.discover_vfos()

    def get_active_vfo(self) -> str:
        """Return the rigctld name of the rig's selected VFO."""
        self._ensure_discovered()
        native = self._get_active_vfo()
        if any(descriptor.id == native for descriptor in self._vfo_descriptors):
            return native
        return self._vfo_descriptors[0].id

    def _descriptor_for(self, vfo_id: str) -> VfoDescriptor:
        for descriptor in self._vfo_descriptors:
            if descriptor.id == vfo_id:
                return descriptor
        raise KeyError(f"unsupported VFO {vfo_id!r}")

    def _resolve_vfo_id(self, vfo_id: str | None = None) -> str:
        self._ensure_discovered()
        if vfo_id is None:
            return self.get_active_vfo()
        self._descriptor_for(vfo_id)
        return vfo_id

    def _validate_target(self, vfo_id: str | None = None) -> str:
        return self._resolve_vfo_id(vfo_id)

    def _native_for_write(self, vfo_id: str | None = None) -> str | None:
        resolved = self._resolve_vfo_id(vfo_id)
        descriptor = self._descriptor_for(resolved)
        if not descriptor.can_write_inactive:
            return None
        return resolved

    def _sibling_natives(self, native: str) -> list[str]:
        self._ensure_discovered()
        return [
            descriptor.id
            for descriptor in self._vfo_descriptors
            if descriptor.can_write_inactive and descriptor.id != native
        ]

    def set_active_vfo(self, vfo_id: str) -> bool:
        resolved = self._resolve_vfo_id(vfo_id)
        descriptor = self._descriptor_for(resolved)
        if not descriptor.can_select:
            return False
        report = self.rigctld_command(f"V {resolved}")
        if "RPRT 0" in report:
            self.current_vfo = resolved
            return True
        return False

    def sendvoicememory(self, memoryspot=1):
        self.rigctld_command(f"\\send_voice_mem {memoryspot}")

    def sendcw(self, texttosend):
        """Send text via rigctld"""
        self.rigctld_command(f"b {texttosend}")

    def stopcw(self):
        """Stop CW via rigctld"""
        self.rigctld_command("\\stop_morse")

    def set_cw_speed(self, speed):
        """Set CW speed via rigctld"""
        self.rigctld_command(f"L {self._get_active_vfo()} KEYSPD {speed}")

    @staticmethod
    def _reply_vfo_missing(report: dict, field: str) -> bool:
        """Return True when rigctld reports that the requested VFO was unknown."""
        value = report.get(field)
        return value is not None and value.strip().lower() == "none"

    def get_vfo(self, vfo_id: str | None = None) -> str:
        """Poll the selected or targeted VFO frequency."""
        native = self._resolve_vfo_id(vfo_id)
        report = self.rigctld_parse(self.rigctld_command(f"f {native}"))
        if self._reply_vfo_missing(report, "get_freq"):
            logger.debug("rigctld did not recognize VFO %r", native)
            return ""
        freq = report.get("Frequency", "")
        if self.is_floatable(freq):
            return str(int(float(freq)))
        return ""

    def get_mode(self, vfo_id: str | None = None) -> str:
        """Return the selected or targeted VFO mode and cache its bandwidth."""
        native = self._resolve_vfo_id(vfo_id)
        report = self.rigctld_parse(self.rigctld_command(f"m {native}"))
        if self._reply_vfo_missing(report, "get_mode"):
            logger.debug("rigctld did not recognize VFO %r", native)
            return ""
        bandwidth = report.get("Passband", "0")
        self.rigctld_bw_by_vfo[native] = bandwidth
        self.rigctld_bw = bandwidth
        return report.get("Mode", "")

    def get_bw(self, vfo_id: str | None = None) -> str:
        """Get the bandwidth cached by the last mode poll for this VFO."""
        native = self._resolve_vfo_id(vfo_id)
        return self.rigctld_bw_by_vfo.get(native, "0")

    def get_power(self) -> int:
        """Get power level from rig"""
        report = self.rigctld_parse(
            self.rigctld_command(f"l {self._get_active_vfo()} RFPOWER")
        )
        # get_level: RFPOWER |0.000000|RPRT 0
        return int(float(report.get("line", 0)) * 100)

    def get_ptt(self) -> str:
        """Get PTT state"""
        report = self.rigctld_parse(self.rigctld_command(f"t {self._get_active_vfo()}"))
        return report.get("PTT", "0")

    def get_mode_list(self) -> list:
        "Get a list of modes supported by the radio"
        # set_mode: VFOA:?|AM CW USB LSB RTTY FM CWR RTTYR PKTLSB PKTUSB FM-D AM-D PSK PSKR
        # RPRT 0
        report = self.rigctld_parse(
            self.rigctld_command(f"M {self._get_active_vfo()} ?")
        )
        return report.get("line", "").split(" ")

    def set_vfo(self, freq: str, vfo_id: str | None = None) -> bool:
        """Set the selected or targeted VFO without changing the active one."""
        native = self._native_for_write(vfo_id)
        if native is None:
            return False
        report = self.rigctld_command(f"F {native} {freq}")
        if self.sync_vfos:
            for other_vfo in self._sibling_natives(native):
                self.rigctld_command(f"F {other_vfo} {freq}")
        return "RPRT 0" in report

    def set_sync_vfos(self, sync_vfos: bool):
        """
        Turn on/off the Sync VFOs feature. Syncs frequencies once when turned
        on and then with every set_vfo().

        It also turns on VFO Tracking mode on supported rigs. On ICOM, setting
        VFOA using CAT doesn't automatically update VFOB even when tracking is
        active, so we still need to set VFOB explicitly.
        """
        self.sync_vfos = sync_vfos
        active_vfo = self._get_active_vfo()
        # turn on SY/Tracking on supported rigs
        self.rigctld_command(f"\\set_func {active_vfo} SYNC {int(self.sync_vfos)}")
        # sync now when activating
        if self.sync_vfos and (freq := self.get_vfo()):
            for other_vfo in self._sibling_natives(active_vfo):
                self.rigctld_command(f"F {other_vfo} {freq}")

    def set_mode(self, mode: str, vfo_id: str | None = None) -> bool:
        """Set the selected or targeted VFO mode."""
        native = self._native_for_write(vfo_id)
        if native is None:
            return False
        report = self.rigctld_command(f"M {native} {mode} -1")
        return "RPRT 0" in report

    def set_bw(self, bw, vfo_id: str | None = None) -> bool:
        """Set the filter width by re-sending the targeted VFO's current mode."""
        native = self._native_for_write(vfo_id)
        if native is None:
            return False
        mode = self.get_mode(vfo_id)
        if not mode:
            return False
        report = self.rigctld_command(f"M {native} {mode} {bw}")
        if "RPRT 0" in report:
            self.rigctld_bw_by_vfo[native] = str(bw)
            self.rigctld_bw = str(bw)
            return True
        return False

    def set_power(self, power):
        """Sets the radios power"""
        if power.isnumeric() and int(power) >= 1 and int(power) <= 100:
            rig_cmd = f"L {self._get_active_vfo()} RFPOWER {float(power) / 100}"
            self.rigctld_command(rig_cmd)
            return True
        else:
            return False

    def ptt_on(self) -> bool:
        """turn ptt on/off

        # T, set_ptt 'PTT'
        # Set 'PTT'.
        # PTT is a value: ‘0’ (RX), ‘1’ (TX), ‘2’ (TX mic), or ‘3’ (TX data).

        # t, get_ptt
        # Get 'PTT' status.
        # Returns PTT as a value in set_ptt above.
        """
        self.rigctld_command(f"T {self._get_active_vfo()} 1")
        return True

    def ptt_off(self) -> bool:
        """turn ptt on/off"""
        self.rigctld_command(f"T {self._get_active_vfo()} 0")
        return True

    def send_cat_string(self, cmdstr=""):
        """send a raw cat string to radio"""
        cmd, thisishex, ok = self._parse_cat_command(cmdstr)
        if not ok or cmd == "":
            return True
        if thisishex:
            # make string "\0x" delimited for rigctld
            payload = "w \\0x" + cmd.replace(" ", "\\0x")
        else:
            payload = "w " + cmd
        logger.debug("%s", f"Sending rig command: [{payload}]")

        report = self.rigctld_command(payload)
        if "RPRT 0" not in report:
            logger.info("rigctld rejected CAT cmd %r -> %s", payload, report.strip())
            return False
        return True
