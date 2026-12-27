"""A UHD-1616 made from the manual, on a TCP port or a pseudo-terminal."""

import asyncio
import os
import re
import tty

from custom_components.orei_uhd_1616.protocol import EDID_MODES

SCALER_TEXT = {1: "bypass mode", 2: "4k->1080p mode", 3: "auto mode"}
LCD_TEXT = {
    0: "lcd off",
    1: "lcd always on",
    2: "lcd on 15 seconds",
    3: "lcd on 30 seconds",
    4: "lcd on 60 seconds",
}
PORTS = range(1, 17)


class FakeMatrix:
    """Answers the commands on pages 22-29 with the replies printed there."""

    def __init__(self) -> None:
        self.model = "UHD-1616"
        self.power = 1
        self.beep = 1
        self.lock = 0
        self.lcd = 3
        self.routes = {port: port for port in PORTS}
        self.stream = dict.fromkeys(PORTS, 1)
        self.scaler = dict.fromkeys(PORTS, 1)
        self.arc = dict.fromkeys(PORTS, 0)
        self.edid = dict.fromkeys(PORTS, 16)
        self.presets: dict[int, dict[int, int]] = {}
        self.dhcp = 0
        self.log: list[str] = []
        self.refuse: str | None = None
        self.port = 0
        self._server: asyncio.Server | None = None
        self._fds: list[int] = []

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._serve, "127.0.0.1", self.port)
        self.port = self._server.sockets[0].getsockname()[1]

    def open_pty(self) -> str:
        """Serve on a pseudo-terminal too, and return its path."""
        master, slave = os.openpty()
        tty.setraw(slave)
        self._fds += [master, slave]
        buffer = bytearray()

        def readable() -> None:
            buffer.extend(os.read(master, 4096))
            while b"!" in buffer:
                command, _, rest = bytes(buffer).partition(b"!")
                buffer[:] = rest
                os.write(master, self.answer(command.decode().strip()).encode())

        asyncio.get_running_loop().add_reader(master, readable)
        return os.ttyname(slave)

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            self._server = None
        if self._fds:
            asyncio.get_running_loop().remove_reader(self._fds[0])
            for fd in self._fds:
                os.close(fd)
            self._fds = []

    async def _serve(self, reader, writer) -> None:
        try:
            while True:
                command = (await reader.readuntil(b"!")).decode()[:-1].strip()
                reply = self.answer(command).encode()
                # Split mid-number, as a network may do
                writer.write(reply[:-3])
                await writer.drain()
                await asyncio.sleep(0.001)
                writer.write(reply[-3:])
        except asyncio.IncompleteReadError, ConnectionError:
            pass
        finally:
            writer.close()

    def answer(self, command: str) -> str:
        self.log.append(command)
        if self.refuse and re.match(self.refuse, command):
            return "error\r\n"
        return "\r\n".join(self._lines(command)) + "\r\n"

    def _lines(self, command: str) -> list[str]:
        def match(pattern: str) -> tuple[int, ...] | None:
            found = re.fullmatch(pattern, command)
            return tuple(map(int, found.groups())) if found else None

        def ports(number: int):
            return PORTS if number == 0 else (number,)

        if command == "r type":
            return [self.model]
        if command == "r power":
            return [f"power {'on' if self.power else 'off'}"]
        if args := match(r"s power ([01])"):
            (self.power,) = args
            if self.power:
                return [
                    "Power on",
                    "System Initializing...",
                    "Initialization Finished!",
                ]
            return ["Power off"]
        if command == "r fw version":
            return ["MCU BOOT: V1.00.01", "MCU APP: V1.02.03", "WEB GUI: V1.04"]
        if command == "r ipconfig":
            return [
                "IP Mode: Static",
                "IP: 192.168.1.72",
                "Subnet Mask: 255.255.255.0",
                "Gateway: 192.168.1.1",
                "TCP/IP port=8000",
                "Telnet port=10",
                "Mac address: 00:1C:91:03:80:01",
            ]
        if args := match(r"s in (\d+) av out (\d+)"):
            for output in ports(args[1]):
                self.routes[output] = args[0]
            return [f"input {args[0]} -> output {out}" for out in ports(args[1])]
        if args := match(r"r av out (\d+)"):
            return [f"input {self.routes[o]} -> output {o}" for o in ports(args[0])]
        if args := match(r"r link in (\d+)"):
            return [
                f"hdmi input {i}: {'connect' if i < 5 else 'disconnect'}"
                for i in ports(args[0])
            ]
        if args := match(r"r link out (\d+)"):
            return [
                f"hdmi output {o}: {'connect' if o < 3 else 'disconnect'}"
                for o in ports(args[0])
            ]
        if args := match(r"s hdmi (\d+) stream ([01])"):
            self.stream |= dict.fromkeys(ports(args[0]), args[1])
            return self._stream(args[0])
        if args := match(r"r hdmi (\d+) stream"):
            return self._stream(args[0])
        if args := match(r"s hdmi (\d+) scaler ([123])"):
            self.scaler |= dict.fromkeys(ports(args[0]), args[1])
            return self._scaler(args[0])
        if args := match(r"r hdmi (\d+) scaler"):
            return self._scaler(args[0])
        if args := match(r"s hdmi (\d+) arc ([01])"):
            self.arc |= dict.fromkeys(ports(args[0]), args[1])
            return self._arc(args[0])
        if args := match(r"r hdmi (\d+) arc"):
            return self._arc(args[0])
        if args := match(r"s edid in (\d+) from (\d+)"):
            self.edid |= dict.fromkeys(ports(args[0]), args[1])
            return self._edid(args[0])
        if args := match(r"r edid in (\d+)"):
            return self._edid(args[0])
        if match(r"r edid data hdmi (\d+)"):
            return ["EDID: 00 FF FF FF FF FF FF 00", "4C 2D"]
        if args := match(r"s beep ([01])"):
            (self.beep,) = args
        if command.endswith("beep") or command.startswith("s beep"):
            return [f"beep {'on' if self.beep else 'off'}"]
        if args := match(r"s lock ([01])"):
            (self.lock,) = args
        if "lock" in command:
            return [f"panel button lock {'on' if self.lock else 'off'}"]
        if args := match(r"s lcd on time ([0-4])"):
            (self.lcd,) = args
        if " lcd " in command:
            return [LCD_TEXT[self.lcd]]
        if args := match(r"s save preset (\d)"):
            self.presets[args[0]] = dict(self.routes)
            return [f"save to preset {args[0]}"]
        if args := match(r"s recall preset (\d)"):
            self.routes = dict(self.presets[args[0]])
            return [f"recall from preset {args[0]}"]
        if args := match(r"s clear preset (\d)"):
            del self.presets[args[0]]
            return [f"clear preset {args[0]}"]
        if args := match(r"r preset (\d)"):
            routes = self.presets[args[0]]
            return [f"input {i} -> output {o}" for o, i in routes.items()]
        if found := re.fullmatch(r"s cec in (\d+) (\S+)", command):
            return [f"input {found[1]} {found[2]} operation"]
        if found := re.fullmatch(r"s cec hdmi out (\d+) (\S+)", command):
            return [f"hdmi output {found[1]} {found[2]}"]
        if args := match(r"s ip mode ([01])"):
            (self.dhcp,) = args
            return [f"Set IP mode:{'DHCP' if self.dhcp else 'Static'}"]
        if command.startswith("s ip addr"):
            if self.dhcp:
                return [
                    "DHCP on, Device can't config static address, set DHCP off first."
                ]
            return [f"Set IP address:{command.split()[-1]}"]
        if found := re.fullmatch(
            r"s (subnet|gateway|tcp/ip port|telnet port) (\S+)", command
        ):
            return [f"Set {found[1]}:{found[2]}"]
        if command in ("s reboot", "s net reboot", "s reset"):
            return ["Reboot..."]
        return ["error"]

    def _stream(self, port: int) -> list[str]:
        words = {1: "Enable", 0: "Disable"}
        if port == 0 and len(set(self.stream.values())) == 1:
            return [f"{words[self.stream[1]]} hdmi all outputs stream"]
        return [
            f"{words[self.stream[o]]} hdmi output {o} stream"
            for o in (PORTS if port == 0 else (port,))
        ]

    def _scaler(self, port: int) -> list[str]:
        return [
            f"hdmi output {o} set to {SCALER_TEXT[self.scaler[o]]}"
            for o in (PORTS if port == 0 else (port,))
        ]

    def _arc(self, port: int) -> list[str]:
        return [
            f"hdmi output {o} arc {'on' if self.arc[o] else 'off'}"
            for o in (PORTS if port == 0 else (port,))
        ]

    def _edid(self, port: int) -> list[str]:
        lines = []
        for number in PORTS if port == 0 else (port,):
            video, _, audio = EDID_MODES[self.edid[number]].partition(", ")
            # The manual shows the value both on one line and over two
            lines += (
                [f"input {number} EDID:{video},", audio]
                if audio
                else [f"input {number} EDID:{video}"]
            )
        return lines
