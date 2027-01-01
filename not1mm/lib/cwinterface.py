"""
K6GTE, CW interface abstraction
Email: michael.bridak@gmail.com
GPL V3
"""

import logging
import socket
from xmlrpc.client import Error, ServerProxy

import serial
from PyQt6.QtCore import QCoreApplication, QTimer

if __name__ == "__main__":
    print("I'm not the program you are looking for.")

logger = logging.getLogger(__name__)


class CW:
    """

    An interface to cwdaemon, PyWinkeyerSerial, and direct serial WinKeyer

    servertype: int 1=cwdaemon, 2=pywinkeyer, 3=rigctld, 4=winkeyer_serial

    """

    def __init__(self, entry: dict, speed: int = 20) -> None:
        cw_type = str(entry.get("cw_type", "none")).lower()
        servertype = {
            "cwdaemon": 1,
            "winkeyer": 2,
            "cat": 3,
            "winkeyer_serial": 4,
        }.get(cw_type)
        if servertype is None:
            raise ValueError(f"Unsupported CW type: {cw_type!r}")
        self.servertype = servertype
        self.cat = None
        self.host = str(entry.get("cw_host") or "localhost")
        self.port = int(entry.get("cw_port") or 6789)
        self.serial_port = str(entry.get("cw_serial_port") or "/dev/ttyUSB0")
        self.key_mode = str(entry.get("cw_key_mode") or "Iambic B")
        self.key_out = str(entry.get("cw_key_out") or "Key Out 1")
        self.paddle_swap = bool(entry.get("cw_paddle_swap", False))
        self.auto_space = bool(entry.get("cw_auto_space", False))
        self.ct_spacing = bool(entry.get("cw_ct_spacing", False))
        self.speed = max(5, min(55, int(speed)))
        self.winkeyer_functions = []
        self._serial = None
        self._serial_ready = False
        self._serial_epoch = 0
        if self.servertype == 2:
            if not self.__check_sane_ip(self.host):
                logger.critical(f"Bad IP: {self.host}")
            else:
                with ServerProxy(f"http://{self.host}:{self.port}") as proxy:
                    try:
                        self.winkeyer_functions = proxy.system.listMethods()
                        logger.debug("%s", f"{self.winkeyer_functions}")
                    except Error as exception:
                        logger.info(
                            "http://%s:%s, xmlrpc error: %s",
                            self.host,
                            self.port,
                            exception,
                        )
                    except ConnectionRefusedError:
                        logger.info(
                            "http://%s:%s, xmlrpc Connection Refused",
                            self.host,
                            self.port,
                        )
            self.set_winkeyer_speed(self.speed)
        elif self.servertype == 4:
            self._open_serial()

    def __check_sane_ip(self, ip: str) -> bool:
        """check if IP address look normal"""
        x = ip.split(".")
        if len(x) != 4:
            return False
        for y in x:
            if not y.isnumeric():
                return False
        return True

    def _open_serial(self) -> None:
        """Open the WinKeyer serial port and perform non-blocking Host Open."""
        self.close()
        epoch = self._serial_epoch
        try:
            ser = serial.Serial(
                self.serial_port,
                baudrate=1200,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_TWO,
                timeout=0.05,
                write_timeout=0.1,
            )
            ser.dtr = True
            ser.rts = False
            self._serial = ser
        except serial.SerialException as exc:
            logger.warning(
                "Unable to open WinKeyer serial port %s: %s", self.serial_port, exc
            )
            self._serial = None
            return

        if QCoreApplication.instance() is None:
            return

        def send_host_open() -> None:
            if epoch != self._serial_epoch or self._serial is None:
                return
            try:
                self._serial.write(b"\x00\x02")
            except serial.SerialException as exc:
                logger.warning("WinKeyer host open failed: %s", exc)
                return
            QTimer.singleShot(500, finish_init)

        def finish_init() -> None:
            if epoch != self._serial_epoch or self._serial is None:
                return
            try:
                if self._serial.in_waiting:
                    self._serial.read(self._serial.in_waiting)
                # POTSET (5-55 WPM), PINCONFIG (0x09), Farnsworth off (0x0D 0x00), mode (0x0E)
                self._serial.write(
                    b"\x05\x05\x32\x00\x09"
                    + bytes([self._build_pin_config()])
                    + b"\x0d\x00\x0e"
                    + bytes([self._build_mode_register()])
                )
                self._serial_ready = True
                self.set_winkeyer_speed(self.speed)
            except serial.serialutil.SerialException as exc:
                logger.warning("WinKeyer serial init failed: %s", exc)

        QTimer.singleShot(1000, send_host_open)

    def _build_pin_config(self) -> int:
        """Build the WinKeyer 0x09 PINCONFIG byte (PTT + Sidetone + KeyOut)."""
        keyout_bits = {
            "Key Out 1": 1 << 2,
            "Key Out 2": 1 << 3,
            "Both": (1 << 2) | (1 << 3),
        }.get(self.key_out, 1 << 2)
        # Bit 0: PTT enable, Bit 1: Sidetone enable
        return 0b00000011 | keyout_bits

    def _build_mode_register(self) -> int:
        """Build the WinKeyer 0x0E mode register byte."""
        mode_bits = {
            "Iambic B": 0b00,
            "Iambic A": 0b01,
            "Ultimatic": 0b10,
            "Bug Mode": 0b11,
        }.get(self.key_mode, 0b00)
        # Bit 7: disable paddle watchdog (1), Bit 6: paddle echo (1),
        # Bits 5-4: key mode, Bit 3: paddle swap, Bit 2: serial echo (1),
        # Bit 1: auto space, Bit 0: CT spacing
        reg = 0b11000100 | (mode_bits << 4)
        if self.paddle_swap:
            reg |= 1 << 3
        if self.auto_space:
            reg |= 1 << 1
        if self.ct_spacing:
            reg |= 1 << 0
        return reg

    def close(self) -> None:
        """Close the WinKeyer serial port if open."""
        self._serial_epoch += 1
        self._serial_ready = False
        if self._serial is not None:
            try:
                if self._serial.is_open:
                    self._serial.write(b"\x00\x03")
                    self._serial.close()
            except serial.SerialException:
                pass
            self._serial = None

    def sendcw(self, texttosend):
        """sends cw to k1el"""
        logger.debug(f"{texttosend=} {self.servertype=}")
        if texttosend:
            if self.servertype == 4:
                self._sendcw_serial(texttosend)
            elif self.servertype == 2:
                self._sendcw_xmlrpc(texttosend)
            elif self.servertype == 1:
                self._sendcw_udp(texttosend)
            elif self.servertype == 3:
                self._sendcwcat(texttosend)

    def _sendcw_serial(self, texttosend: str) -> None:
        """Send CW text directly over the WinKeyer serial port."""
        if self._serial is None or not self._serial_ready:
            return
        payload = texttosend.upper().encode("ascii", "ignore")
        if not payload:
            return
        try:
            self._serial.write(payload)
        except serial.SerialException as exc:
            logger.warning("WinKeyer serial write failed: %s", exc)

    def _sendcw_xmlrpc(self, texttosend):
        """sends cw to xmlrpc"""
        logger.debug("xmlrpc: %s", texttosend)
        if texttosend and self.__check_sane_ip(self.host):
            with ServerProxy(f"http://{self.host}:{self.port}") as proxy:
                try:
                    proxy.k1elsendstring(texttosend)
                except Error as exception:
                    logger.debug(
                        "http://%s:%s, xmlrpc error: %s",
                        self.host,
                        self.port,
                        exception,
                    )
                except ConnectionRefusedError:
                    logger.debug(
                        "http://%s:%s, xmlrpc Connection Refused", self.host, self.port
                    )
        else:
            logger.critical(f"Bad IP: {self.host}")

    def _sendcw_udp(self, texttosend):
        """send cw to udp port"""
        logger.debug("UDP: %s", texttosend)
        if texttosend and self.__check_sane_ip(self.host):
            server_address_port = (self.host, self.port)
            # bufferSize          = 1024
            udp_client_socket = socket.socket(
                family=socket.AF_INET, type=socket.SOCK_DGRAM
            )
            try:
                udp_client_socket.sendto(
                    bytes(texttosend, "utf-8"), server_address_port
                )
            except socket.gaierror:
                ...
        else:
            logger.critical(f"Bad IP: {self.host.encode()}")

    def _sendcwcat(self, texttosend):
        """..."""

    def set_winkeyer_speed(self, speed):
        """Set WinKeyer speed (WPM)."""
        wpm = max(5, min(55, int(speed)))
        self.speed = wpm
        if self.servertype == 4:
            if self._serial is not None and self._serial_ready:
                try:
                    self._serial.write(bytes([0x02, wpm]))
                except serial.SerialException as exc:
                    logger.warning("WinKeyer serial speed failed: %s", exc)
            return
        if not self.__check_sane_ip(self.host):
            logger.critical(f"Bad IP: {self.host}")
            return
        with ServerProxy(f"http://{self.host}:{self.port}") as proxy:
            try:
                if "setspeed" in self.winkeyer_functions:
                    proxy.setspeed(wpm)
            except Error as exception:
                logger.info(
                    "http://%s:%s, xmlrpc error: %s", self.host, self.port, exception
                )
            except ConnectionRefusedError:
                logger.info(
                    "http://%s:%s, xmlrpc Connection Refused", self.host, self.port
                )

    def winkeyer_stop(self):
        """Abort CW output and clear the WinKeyer buffer."""
        if self.servertype == 4:
            if self._serial is not None and self._serial_ready:
                try:
                    self._serial.write(b"\x0a")
                except serial.SerialException as exc:
                    logger.warning("WinKeyer serial clear failed: %s", exc)
            return
        if not self.__check_sane_ip(self.host):
            logger.critical(f"Bad IP: {self.host}")
            return
        with ServerProxy(f"http://{self.host}:{self.port}") as proxy:
            try:
                if "clearbuffer" in self.winkeyer_functions:
                    proxy.clearbuffer()
            except Error as exception:
                logger.info(
                    "http://%s:%s, xmlrpc error: %s", self.host, self.port, exception
                )
            except ConnectionRefusedError:
                logger.info(
                    "http://%s:%s, xmlrpc Connection Refused", self.host, self.port
                )
