"""The ASCII protocol of the UHD-1616, from pages 22-29 of its manual.

No Home Assistant dependencies. In commands, port 0 means every port.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import re

ALL = 0
ALL_PORTS = range(1, 17)

SCALER_MODES = {1: "bypass", 2: "4k_to_1080p", 3: "auto"}
LCD_MODES = {0: "off", 1: "always_on", 2: "15s", 3: "30s", 4: "60s"}

_AUDIO = ("Stereo Audio 2.0", "Dolby/DTS 5.1", "HD Audio 7.1")
EDID_MODES: dict[int, str] = dict(
    enumerate(
        [
            *(
                f"{video}, {audio}"
                for video in (
                    "1080p",
                    "1080i",
                    "3D",
                    "4K2K30_444",
                    "4K2K60_420",
                    "4K2K60_444",
                )
                for audio in _AUDIO
            ),
            *(f"4K2K60_444, {audio} HDR" for audio in _AUDIO),
            "USER1",
            "USER2",
            *(f"Copy HDMI Out {output}" for output in ALL_PORTS),
        ],
        start=1,
    )
)

CEC_INPUT_COMMANDS = (
    "on",
    "off",
    "menu",
    "back",
    "up",
    "down",
    "left",
    "right",
    "enter",
    "play",
    "pause",
    "stop",
    "rew",
    "ff",
    "previous",
    "next",
    "mute",
    "vol-",
    "vol+",
)
CEC_OUTPUT_COMMANDS = ("on", "off", "mute", "vol-", "vol+", "active")


def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


_EDID_BY_TEXT = {_squash(name): index for index, name in EDID_MODES.items()}


def _parse_edid_mode(text: str) -> int | None:
    squashed = _squash(text)
    if (index := _EDID_BY_TEXT.get(squashed)) is not None:
        return index
    # The manual names the copy modes in two ways, "copy from hdmi output 1" too
    if match := re.search(r"copy\D*(\d+)$", squashed):
        index = 23 + int(match[1])
        return index if index in EDID_MODES else None
    return None


def _parse_scaler(text: str) -> int | None:
    text = text.lower()
    for mode, word in ((1, "bypass"), (2, "1080"), (3, "auto")):
        if word in text:
            return mode
    return None


def _on(word: str) -> bool:
    return word.lower() in ("on", "enable", "connect")


def _by_port[T](
    pattern: str, convert: Callable[[str], T | None], flags: int = 0
) -> Callable[[str], dict[int, T]]:
    """Build a parser for replies with one "<port> ... <value>" per match."""
    compiled = re.compile(pattern, re.IGNORECASE | flags)

    def parse(text: str) -> dict[int, T]:
        found: dict[int, T] = {}
        for match in compiled.finditer(text):
            if (value := convert(match["value"])) is None:
                continue
            port = match["port"]
            for number in (int(port),) if port.isdigit() else ALL_PORTS:
                found[number] = value
        return found

    return parse


def _single[T](
    pattern: str, convert: Callable[[str], T | None]
) -> Callable[[str], dict[int, T]]:
    """Build a parser for a matrix-wide value, stored under port 0."""
    compiled = re.compile(pattern, re.IGNORECASE)

    def parse(text: str) -> dict[int, T]:
        if match := compiled.search(text):
            if (value := convert(match["value"])) is not None:
                return {ALL: value}
        return {}

    return parse


def _parse_lcd(text: str) -> int | None:
    text = text.lower()
    for mode, word in ((1, "always"), (2, "15"), (3, "30"), (4, "60"), (0, "off")):
        if word in text:
            return mode
    return None


@dataclass(frozen=True)
class Setting:
    """Something the matrix reports, and how to change it if it can be changed."""

    query: str
    parse: Callable[[str], dict[int, int | bool]]
    command: str = ""
    count: int = 16
    multiline: bool = False  # one value may span several lines


_PORT = r"(?P<port>\d+|all)"

POWER = "power"
ROUTE = "route"
INPUT_LINK = "input_link"
OUTPUT_LINK = "output_link"
STREAM = "stream"
SCALER = "scaler"
ARC = "arc"
EDID = "edid"
BEEP = "beep"
LOCK = "lock"
LCD = "lcd"

SETTINGS: dict[str, Setting] = {
    POWER: Setting(
        "r power!",
        _single(r"\bpower (?P<value>on|off)\b", _on),
        "s power {value}!",
        count=1,
    ),
    # Keyed by output; the value is the input
    ROUTE: Setting(
        "r av out 0!",
        _by_port(r"input\s*(?P<value>\d+)\s*->\s*output\s*(?P<port>\d+)", int),
        "s in {value} av out {port}!",
    ),
    INPUT_LINK: Setting(
        "r link in 0!", _by_port(rf"input\s*{_PORT}\s*:\s*(?P<value>\w+)", _on)
    ),
    OUTPUT_LINK: Setting(
        "r link out 0!", _by_port(rf"output\s*{_PORT}\s*:\s*(?P<value>\w+)", _on)
    ),
    STREAM: Setting(
        "r hdmi 0 stream!",
        _by_port(
            r"(?P<value>enable|disable)\s+hdmi\s+(?:output\s*)?"
            rf"{_PORT}(?:\s+outputs?)?\s+stream",
            _on,
        ),
        "s hdmi {port} stream {value}!",
    ),
    SCALER: Setting(
        "r hdmi 0 scaler!",
        _by_port(
            rf"hdmi\s+(?:output\s*)?{_PORT}(?:\s+outputs?)?\s+set\s+to\s+(?P<value>[^\r\n]+)",
            _parse_scaler,
        ),
        "s hdmi {port} scaler {value}!",
    ),
    ARC: Setting(
        "r hdmi 0 arc!",
        _by_port(
            rf"hdmi\s+(?:output\s*)?{_PORT}(?:\s+outputs?)?\s+arc\s+(?P<value>on|off)",
            _on,
        ),
        "s hdmi {port} arc {value}!",
    ),
    EDID: Setting(
        "r edid in 0!",
        _by_port(
            r"input\s*(?P<port>\d+)\s*EDID\s*:(?P<value>.*?)(?=input\s*\d+\s*EDID|\Z)",
            _parse_edid_mode,
            re.DOTALL,
        ),
        "s edid in {port} from {value}!",
        multiline=True,
    ),
    BEEP: Setting(
        "r beep!", _single(r"\bbeep (?P<value>on|off)\b", _on), "s beep {value}!", 1
    ),
    LOCK: Setting(
        "r lock!", _single(r"\block (?P<value>on|off)\b", _on), "s lock {value}!", 1
    ),
    LCD: Setting(
        "r lcd mode!",
        _single(r"\blcd (?P<value>[^\r\n]+)", _parse_lcd),
        "s lcd on time {value}!",
        1,
    ),
}

FAST_SETTINGS = (ROUTE, INPUT_LINK, OUTPUT_LINK)
SLOW_SETTINGS = (STREAM, SCALER, ARC, EDID, BEEP, LOCK, LCD)

GET_MODEL = "r type!"
GET_FIRMWARE = "r fw version!"
GET_NETWORK = "r ipconfig!"
GET_STATUS = "r status!"
REBOOT = "s reboot!"
FACTORY_RESET = "s reset!"
NETWORK_REBOOT = "s net reboot!"

IP_MODE = "ip_mode"
IP_ADDRESS = "ip_address"
SUBNET = "subnet_mask"
GATEWAY = "gateway"
TCP_PORT = "tcp_port"
TELNET_PORT = "telnet_port"
MAC = "mac_address"

_IPV4 = r"\d+\.\d+\.\d+\.\d+"
_NETWORK_PATTERNS = {
    IP_MODE: r"IP Mode\s*:\s*(\w+)",
    IP_ADDRESS: rf"\bIP(?: address)?\s*:\s*({_IPV4})",
    SUBNET: rf"Subnet Mask\s*:\s*({_IPV4})",
    GATEWAY: rf"Gateway\s*:\s*({_IPV4})",
    TCP_PORT: r"TCP/IP port\s*[=:]\s*(\d+)",
    TELNET_PORT: r"Telnet port\s*[=:]\s*(\d+)",
    MAC: r"Mac address\s*:\s*((?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2})",
}

# In the order they must be sent: a fixed address is refused while DHCP is on
NETWORK_COMMANDS = {
    IP_MODE: "s ip mode {value}!",
    IP_ADDRESS: "s ip addr {value}!",
    SUBNET: "s subnet {value}!",
    GATEWAY: "s gateway {value}!",
    TCP_PORT: "s tcp/ip port {value}!",
    TELNET_PORT: "s telnet port {value}!",
}


def parse_network(text: str) -> dict[str, str]:
    """Return the settings found in a network reply."""
    return {
        key: match[1]
        for key, pattern in _NETWORK_PATTERNS.items()
        if (match := re.search(pattern, text, re.IGNORECASE))
    }


def parse_firmware(text: str) -> str | None:
    """Return the version of the main firmware."""
    match = re.search(r"MCU APP\s*:\s*(V?[\d.]+)", text, re.IGNORECASE)
    return match[1] if match else None


def clean(text: str) -> str:
    """Return a reply on one line, for error messages."""
    return " ".join(re.sub(r"[^\x20-\x7e]", " ", text).split()).strip("> ")[:200]


def clean_edid(text: str) -> str:
    """Return the hex bytes of an EDID data reply."""
    return " ".join(re.findall(r"\b[0-9A-F]{2}\b", text.split(":", 1)[-1], re.I))
