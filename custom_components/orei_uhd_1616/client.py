"""Client for the UHD-1616, over TCP or serial. No Home Assistant dependencies.

Both use the same commands.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
import logging
import re

from serialx import SerialException, open_serial_connection

from . import protocol as p

_LOGGER = logging.getLogger(__name__)

CONNECT_TIMEOUT = 5
REPLY_TIMEOUT = 3  # until the first byte of a reply
IDLE_TIMEOUT = 0.5  # a reply is over after this much silence

type Values = dict[int, int | bool]
type Streams = tuple[asyncio.StreamReader, asyncio.StreamWriter]

_IO_ERRORS = (OSError, SerialException, ValueError)


class OreiError(Exception):
    """The matrix did not do what was asked."""


class OreiConnectionError(OreiError):
    """The matrix could not be reached, or did not answer."""


@dataclass(frozen=True)
class MatrixState:
    """What the matrix last reported."""

    settings: dict[str, Values] = field(default_factory=dict)
    network: dict[str, str] = field(default_factory=dict)
    firmware: str | None = None

    @property
    def power(self) -> bool:
        """Return whether the matrix is on, as opposed to in standby."""
        return bool(self.get(p.POWER))

    def get(self, setting: str, port: int = p.ALL) -> int | bool | None:
        """Return one value, or None when the matrix did not report it."""
        return self.settings.get(setting, {}).get(port)

    def updated(self, setting: str, values: Values) -> MatrixState:
        """Return a copy with some values of a setting changed."""
        merged = self.settings.get(setting, {}) | values
        return replace(self, settings=self.settings | {setting: merged})


class _Connection:
    def __init__(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        self._reader = reader
        self._writer = writer

    async def send(
        self, command: str, done: Callable[[str], bool] | None = None
    ) -> str:
        """Send a command and return the reply, without an echo of the command.

        The protocol has no end-of-reply marker. The reply is over when done()
        accepts the complete lines so far, or when the matrix goes quiet.
        """
        text = ""
        try:
            self._writer.write(f"{command}\r\n".encode("ascii"))
            await self._writer.drain()
            while not (done and done(_whole_lines(text))):
                async with asyncio.timeout(IDLE_TIMEOUT if text else REPLY_TIMEOUT):
                    data = await self._reader.read(4096)
                if not data:
                    break
                text += data.decode("ascii", errors="ignore")
        except TimeoutError:
            pass
        except _IO_ERRORS as err:
            if not text:
                raise OreiConnectionError(f"connection lost: {err}") from err
        _LOGGER.debug("%s -> %r", command, text)
        return text.replace(command, "")


class OreiClient:
    """Talks to the matrix over one short connection at a time.

    Commands are serialized, because replies do not say which command they
    answer.
    """

    def __init__(self, address: str, open_streams: Callable[[], Awaitable[Streams]]):
        """Initialize the client. Use tcp() or serial() instead."""
        self._address = address
        self._open_streams = open_streams
        self._lock = asyncio.Lock()

    @classmethod
    def tcp(cls, host: str, port: int) -> OreiClient:
        """Return a client for a matrix on the network."""
        return cls(f"{host}:{port}", lambda: asyncio.open_connection(host, port))

    @classmethod
    def serial(cls, device: str, baudrate: int) -> OreiClient:
        """Return a client for a matrix on a serial port, 8N1."""
        return cls(device, lambda: open_serial_connection(device, baudrate=baudrate))

    @asynccontextmanager
    async def _connect(self) -> AsyncIterator[_Connection]:
        async with self._lock:
            try:
                async with asyncio.timeout(CONNECT_TIMEOUT):
                    reader, writer = await self._open_streams()
            except (*_IO_ERRORS, TimeoutError) as err:
                raise OreiConnectionError(
                    f"cannot connect to {self._address}: {err or 'timed out'}"
                ) from err
            try:
                yield _Connection(reader, writer)
            finally:
                writer.close()
                try:
                    async with asyncio.timeout(1):
                        await writer.wait_closed()
                except (*_IO_ERRORS, TimeoutError):
                    pass

    async def send(self, command: str) -> str:
        """Send any command and return the reply, which must not be empty."""
        async with self._connect() as connection:
            reply = await connection.send(command)
        if not reply.strip():
            raise OreiConnectionError(f"no reply to {command!r}")
        return reply

    async def get_model(self) -> str:
        """Ask for the model name."""
        return p.clean(await self.send(p.GET_MODEL))

    async def get_network(self) -> dict[str, str]:
        """Read the network settings."""
        return p.parse_network(await self.send(p.GET_NETWORK))

    async def get_state(self, previous: MatrixState, full: bool) -> MatrixState:
        """Read the state. The settings that rarely change are read when full."""
        async with self._connect() as connection:
            if not (power := await _read(connection, p.POWER)):
                raise OreiConnectionError("no usable reply to the power query")
            state = previous.updated(p.POWER, power)
            if not state.power:
                return state

            settings = p.FAST_SETTINGS + (p.SLOW_SETTINGS if full else ())
            for setting in settings:
                values = await _read(connection, setting)
                if not values:
                    _LOGGER.debug("No usable reply to the %s query", setting)
                state = replace(state, settings=state.settings | {setting: values})
            if not state.settings[p.ROUTE]:
                raise OreiConnectionError("no usable reply to the routing query")
            if full:
                network = p.parse_network(await connection.send(p.GET_NETWORK))
                firmware = p.parse_firmware(await connection.send(p.GET_FIRMWARE))
                state = replace(
                    state, network=network, firmware=firmware or state.firmware
                )
            return state

    async def set(self, setting: str, value: int, port: int = p.ALL) -> Values:
        """Change a setting and return the values the matrix confirmed."""
        definition = p.SETTINGS[setting]
        command = definition.command.format(port=port, value=int(value))
        ports = p.ALL_PORTS if definition.count > 1 and port == p.ALL else (port,)
        wanted: Values = dict.fromkeys(ports, value)

        def confirmed(text: str) -> bool:
            return wanted.items() <= definition.parse(text).items()

        async with self._connect() as connection:
            reply = await connection.send(command, confirmed)
            if not confirmed(reply):
                # The reply may be worded differently, so ask
                values = await _read(connection, setting)
                if not wanted.items() <= values.items():
                    raise OreiError(
                        f"the matrix did not confirm {command!r}. "
                        f"It replied: {p.clean(reply) or 'nothing'}"
                    )
        return wanted

    async def send_cec(self, output: bool, port: int, command: str) -> None:
        """Send a CEC command to the device on an input or an output."""
        target = "hdmi out" if output else "in"
        reply = await self.send(f"s cec {target} {port} {command}!")
        expected = "output" if output else "input"
        if not re.search(rf"\b{expected}\s*{port}\b", reply, re.IGNORECASE):
            raise OreiError(f"CEC command {command!r} failed: {p.clean(reply)}")

    async def preset(self, action: str, preset: int) -> None:
        """Save, recall or clear a preset."""
        reply = await self.send(f"s {action} preset {preset}!")
        if not re.search(rf"\bpreset\s*{preset}\b", reply, re.IGNORECASE):
            raise OreiError(f"could not {action} preset {preset}: {p.clean(reply)}")

    async def get_preset(self, preset: int) -> Values:
        """Return the routes stored in a preset, as output -> input."""
        reply = await self.send(f"r preset {preset}!")
        return p.SETTINGS[p.ROUTE].parse(reply)

    async def set_network(self, changes: dict[str, str | int]) -> None:
        """Store network settings. They apply after a network reboot."""
        async with self._connect() as connection:
            for key, template in p.NETWORK_COMMANDS.items():
                if key not in changes:
                    continue
                command = template.format(value=changes[key])
                reply = await connection.send(command)
                if not re.search(r"\bset\b.*:", reply, re.IGNORECASE):
                    raise OreiError(
                        f"{command!r} was refused: {p.clean(reply) or 'no reply'}"
                    )


async def _read(connection: _Connection, setting: str) -> Values:
    definition = p.SETTINGS[setting]

    def complete(text: str) -> bool:
        return len(definition.parse(text)) >= definition.count

    return definition.parse(
        await connection.send(
            definition.query, None if definition.multiline else complete
        )
    )


def _whole_lines(text: str) -> str:
    """Drop an unfinished last line, so that "input 16" is never read as 1."""
    return text[: max(text.rfind("\n"), text.rfind("\r")) + 1]
