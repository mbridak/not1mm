"""
K6GTE, CAT interface abstraction
Email: michael.bridak@gmail.com
GPL V3

rig.cwio_set_wpm          n:i  set cwio WPM
rig.cwio_text             i:s  send text via cwio interface
rig.cwio_send             n:i  cwio transmit 1/0 (on/off)
command lines to test the CW API via XMLRPC

Setting WPM
curl -d "<?xml version='1.0'?><methodCall><methodName>rig.cwio_set_wpm</methodName><params><param><value><i4>28</i4></value></param></params></methodCall>" http://localhost:12345

Setting the text to send
curl -d "<?xml version='1.0'?><methodCall><methodName>rig.cwio_text</methodName><params><param><value><string>test test test</string></value></param></params></methodCall>" http://localhost:12345

Enable send
curl -d "<?xml version='1.0'?><methodCall><methodName>rig.cwio_send</methodName><params><param><value><i4>1</i4></value></param></params></methodCall>" http://localhost:12345
"""

import http
import logging
import socket
import xmlrpc.client

from not1mm.lib.cat_interface import CAT
from not1mm.lib.vfo import VfoDescriptor

if __name__ == "__main__":
    print("I'm not the program you are looking for.")

logger = logging.getLogger(__name__)
_MISSING = object()


class FlrigCAT(CAT):
    """CAT control via flrig"""

    def __init__(self, host: str, port: int) -> None:
        """
        Computer Aided Transceiver abstraction class.
        Offers a normalized interface; this is the flrig class.

        Takes 2 inputs to setup the class.

        A string defining the host, example: 'localhost' or '127.0.0.1'

        An integer defining the network port used.
        Commonly 12345 for flrig.

        A variable 'online' is set to True if no error was encountered,
        otherwise False.
        """
        super().__init__(host, port)
        self.server = None
        self.interface = "flrig"
        self._vfo_descriptors: list[VfoDescriptor] = []
        self._vfo_ids: set[str] = set()
        self._two_vfo = False
        self._can_select_vfo = False

        target = f"http://{self.host}:{self.port}"
        logger.debug("%s", target)
        self.server = xmlrpc.client.ServerProxy(target)
        self.online = True
        try:
            _ = self.server.main.get_version()
        except (
            ConnectionRefusedError,
            xmlrpc.client.Fault,
            http.client.BadStatusLine,
            socket.gaierror,
            TimeoutError,
            OSError,
        ):
            self.online = False

    def _probe_rig(self, name: str, *args):
        """Call an optional XML-RPC method without changing online state."""
        try:
            return getattr(self.server.rig, name)(*args)
        except Exception as exception:  # noqa: BLE001 - capability probe
            logger.debug("flrig probe %s failed: %s", name, exception)
            return _MISSING

    def _rig_call(self, name: str, *args):
        """Call a required XML-RPC method, updating online on transport errors."""
        try:
            self.online = True
            return getattr(self.server.rig, name)(*args)
        except (
            ConnectionRefusedError,
            xmlrpc.client.Fault,
            http.client.BadStatusLine,
            http.client.CannotSendRequest,
            http.client.ResponseNotReady,
            AttributeError,
            ValueError,
            TimeoutError,
            OSError,
        ) as exception:
            self.online = False
            logger.debug("%s: %s", name, exception)
            return _MISSING

    def discover_vfos(self) -> list[VfoDescriptor]:
        """Probe flrig's per-VFO XML-RPC methods and active VFO indicator."""
        active = self._probe_rig("get_AB")
        probe_a = self._probe_rig("get_vfoA")
        probe_b = None if probe_a is _MISSING else self._probe_rig("get_vfoB")
        logger.debug(
            "flrig VFO discovery get_AB=%r get_vfoA=%r get_vfoB=%r",
            active,
            probe_a,
            probe_b,
        )
        can_select = isinstance(active, str) and active.strip().upper() in ("A", "B")
        if probe_a is _MISSING:
            descriptors = [
                VfoDescriptor(
                    "A",
                    "VFO A",
                    can_read_inactive=False,
                    can_write_inactive=False,
                    can_select=False,
                )
            ]
            self._two_vfo = False
        else:
            has_b = probe_b is not _MISSING
            descriptors = [
                VfoDescriptor(
                    "A",
                    "VFO A",
                    can_read_inactive=True,
                    can_write_inactive=True,
                    can_select=can_select and has_b,
                )
            ]
            if has_b:
                descriptors.append(
                    VfoDescriptor(
                        "B",
                        "VFO B",
                        can_read_inactive=True,
                        can_write_inactive=True,
                        can_select=can_select,
                    )
                )
            self._two_vfo = has_b
        self._can_select_vfo = can_select and self._two_vfo
        self._vfo_descriptors = descriptors
        self._vfo_ids = {descriptor.id for descriptor in descriptors}
        logger.debug(
            "flrig VFO discovery descriptors=%r can_select=%r",
            [(descriptor.id, descriptor.label) for descriptor in descriptors],
            can_select and self._two_vfo,
        )
        return descriptors

    def _resolve_vfo(self, vfo_id: str | None = None) -> str:
        if not self._vfo_descriptors:
            self.discover_vfos()
        if vfo_id is None:
            return self.get_active_vfo()
        if vfo_id not in self._vfo_ids:
            raise KeyError(f"unsupported VFO {vfo_id!r}")
        return vfo_id

    def _validate_target(self, vfo_id: str | None = None) -> str:
        return self._resolve_vfo(vfo_id)

    def get_active_vfo(self) -> str:
        if not self._vfo_ids:
            self.discover_vfos()
        if self._two_vfo:
            active = self._probe_rig("get_AB")
            if isinstance(active, str) and active.strip().upper() in ("A", "B"):
                return active.strip().upper()
        return "A"

    def set_active_vfo(self, vfo_id: str) -> bool:
        self._resolve_vfo(vfo_id)
        if not self._can_select_vfo or vfo_id not in ("A", "B"):
            return False
        result = self._rig_call("set_AB", vfo_id)
        return result is not _MISSING and result is not False

    def sendcw(self, texttosend):
        """..."""
        logger.debug(f"{texttosend=} {self.interface=}")
        self.sendcwxmlrpc(texttosend)

    def sendcwxmlrpc(self, texttosend):
        """Add text to flrig's cw send buffer."""
        logger.debug(f"{texttosend=}")
        try:
            self.online = True
            self.server.rig.cwio_text(texttosend)
            return
        except (
            ConnectionRefusedError,
            xmlrpc.client.Fault,
            http.client.BadStatusLine,
            http.client.CannotSendRequest,
            http.client.ResponseNotReady,
            TimeoutError,
            OSError,
        ) as exception:
            self.online = False
            logger.debug("%s", f"{exception}")
        return False

    def stopcw(self):
        self.set_cw_send(False)
        self.set_cw_send(True)

    def set_cw_send(self, send: bool) -> None:
        """Turn on flrig cw keyer send flag."""
        try:
            self.online = True
            self.server.rig.cwio_send(int(send))
        except (
            ConnectionRefusedError,
            xmlrpc.client.Fault,
            http.client.BadStatusLine,
            http.client.CannotSendRequest,
            http.client.ResponseNotReady,
            ValueError,
            TimeoutError,
            OSError,
        ) as exception:
            self.online = False
            logger.debug("%s", f"{exception}")

    def set_cw_speed(self, speed):
        """Set flrig's CW send speed"""
        try:
            self.online = True
            self.server.rig.cwio_set_wpm(int(speed))
        except (
            ConnectionRefusedError,
            xmlrpc.client.Fault,
            http.client.BadStatusLine,
            http.client.CannotSendRequest,
            http.client.ResponseNotReady,
            ValueError,
            TimeoutError,
            OSError,
        ) as exception:
            self.online = False
            logger.debug("%s", f"{exception}")

    def get_vfo(self, vfo_id: str | None = None) -> str:
        """Poll the selected or targeted VFO frequency."""
        target = self._resolve_vfo(vfo_id)
        method = f"get_vfo{target}" if self._two_vfo else "get_vfo"
        value = self._rig_call(method)
        if value is _MISSING:
            return ""
        logger.debug("%s=%r", method, value)
        return value

    def get_mode(self, vfo_id: str | None = None) -> str:
        """Return the selected or targeted VFO mode."""
        target = self._resolve_vfo(vfo_id)
        method = f"get_mode{target}" if self._two_vfo else "get_mode"
        value = self._rig_call(method)
        if value is _MISSING:
            return ""
        logger.debug("%s=%r", method, value)
        return value

    def get_bw(self, vfo_id: str | None = None):
        """Get the selected or targeted VFO bandwidth."""
        target = self._resolve_vfo(vfo_id)
        method = f"get_bw{target}" if self._two_vfo else "get_bw"
        bandwidth = self._rig_call(method)
        if bandwidth is _MISSING:
            return ""
        if isinstance(bandwidth, (list, tuple)):
            return bandwidth[0] if bandwidth else ""
        return bandwidth

    def get_power(self):
        """Get power level from rig"""
        try:
            self.online = True
            return self.server.rig.get_power()
        except (
            ConnectionRefusedError,
            xmlrpc.client.Fault,
            http.client.BadStatusLine,
            http.client.CannotSendRequest,
            http.client.ResponseNotReady,
            TimeoutError,
            OSError,
        ) as exception:
            self.online = False
            logger.debug("getpower_flrig: %s", f"{exception}")
            return ""

    def get_ptt(self):
        """Get PTT state"""
        try:
            self.online = True
            return self.server.rig.get_ptt()
        except (
            ConnectionRefusedError,
            xmlrpc.client.Fault,
            http.client.BadStatusLine,
            http.client.CannotSendRequest,
            http.client.ResponseNotReady,
            TimeoutError,
            OSError,
        ) as exception:
            self.online = False
            logger.debug("%s", f"{exception}")
        return "0"

    def get_mode_list(self):
        "Get a list of modes supported by the radio"
        try:
            self.online = True
            mode_list = self.server.rig.get_modes()
            logger.debug(f"{mode_list=}")
            return mode_list
        except (
            ConnectionRefusedError,
            xmlrpc.client.Fault,
            http.client.BadStatusLine,
            http.client.CannotSendRequest,
            http.client.ResponseNotReady,
            AttributeError,
            TimeoutError,
            OSError,
        ) as exception:
            self.online = False
            logger.debug("%s", f"{exception}")
        return ""

    def set_vfo(self, freq: str, vfo_id: str | None = None) -> bool:
        """Set the selected or targeted VFO without changing the active one."""
        target = self._resolve_vfo(vfo_id)
        if self._two_vfo:
            try:
                result = self._rig_call(f"set_vfo{target}", float(freq))
            except ValueError:
                return False
            if result is _MISSING:
                return False
            return result if isinstance(result, bool) else True
        try:
            return self.__setvfo_flrig(freq)
        except ValueError:
            ...
        return False

    def __setvfo_flrig(self, freq: str) -> bool:
        """Sets the radios vfo"""
        try:
            self.online = True
            return self.server.rig.set_frequency(float(freq))
        except (
            ConnectionRefusedError,
            xmlrpc.client.Fault,
            http.client.BadStatusLine,
            http.client.CannotSendRequest,
            http.client.ResponseNotReady,
            AttributeError,
            TimeoutError,
            OSError,
        ) as exception:
            self.online = False
            logger.debug("setvfo_flrig: %s", f"{exception}")
        return False

    def set_mode(self, mode: str, vfo_id: str | None = None) -> bool:
        """Set the selected or targeted VFO mode."""
        target = self._resolve_vfo(vfo_id)
        method = f"set_mode{target}" if self._two_vfo else "set_mode"
        result = self._rig_call(method, mode)
        if result is _MISSING:
            return False
        return result if isinstance(result, bool) else True

    def set_power(self, power):
        """Sets the radios power"""
        try:
            self.online = True
            return self.server.rig.set_power(power)
        except (
            ConnectionRefusedError,
            xmlrpc.client.Fault,
            http.client.BadStatusLine,
            http.client.CannotSendRequest,
            http.client.ResponseNotReady,
            AttributeError,
            TimeoutError,
            OSError,
        ) as exception:
            self.online = False
            logger.debug("setpower_flrig: %s", f"{exception}")
            return False

    def ptt_on(self):
        """turn ptt on/off"""
        try:
            self.online = True
            return self.server.rig.set_ptt(1)
        except (
            ConnectionRefusedError,
            xmlrpc.client.Fault,
            http.client.BadStatusLine,
            http.client.CannotSendRequest,
            http.client.ResponseNotReady,
            AttributeError,
            TimeoutError,
            OSError,
        ) as exception:
            self.online = False
            logger.debug("%s", f"{exception}")
        return "0"

    def ptt_off(self):
        """turn ptt on/off"""
        try:
            self.online = True
            return self.server.rig.set_ptt(0)
        except (
            ConnectionRefusedError,
            xmlrpc.client.Fault,
            http.client.BadStatusLine,
            http.client.CannotSendRequest,
            http.client.ResponseNotReady,
            AttributeError,
            TimeoutError,
            OSError,
        ) as exception:
            self.online = False
            logger.debug("%s", f"{exception}")
        return "0"

    def send_cat_string(self, cmdstr=""):
        """send a raw cat string to radio"""
        cmd, thisishex, ok = self._parse_cat_command(cmdstr)
        if not ok or cmd == "":
            return True
        if thisishex:
            # make string " x" delimited (again) for flrig
            cmd = "x" + cmd
            cmd = cmd.replace(" ", " x")
        else:
            """ascii - do nothing"""
        logger.debug("%s", f"Sending rig command: [{cmd}]")
        try:
            return self.server.rig.cat_string(cmd)
        except (
            ConnectionRefusedError,
            xmlrpc.client.Fault,
            http.client.BadStatusLine,
            http.client.CannotSendRequest,
            http.client.ResponseNotReady,
            AttributeError,
            TimeoutError,
            OSError,
        ) as exception:
            self.online = False
            logger.debug("%s", f"{exception}")
        return "0"
