"""Polls the matrix and shares its state with the entities."""

from __future__ import annotations

from collections.abc import Awaitable, Mapping
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_DEVICE, CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .client import MatrixState, OreiClient, OreiError
from .const import (
    CONF_BAUDRATE,
    CONF_INPUTS,
    CONF_OUTPUTS,
    DOMAIN,
    SCAN_INTERVAL,
    SETTINGS_EVERY,
)
from .protocol import ALL

_LOGGER = logging.getLogger(__name__)

type OreiConfigEntry = ConfigEntry[OreiCoordinator]


def create_client(data: Mapping[str, Any]) -> OreiClient:
    """Create the client for the connection the user chose."""
    if CONF_DEVICE in data:
        return OreiClient.serial(data[CONF_DEVICE], data[CONF_BAUDRATE])
    return OreiClient.tcp(data[CONF_HOST], data[CONF_PORT])


class OreiCoordinator(DataUpdateCoordinator[MatrixState]):
    """Keeps the matrix state up to date."""

    config_entry: OreiConfigEntry

    def __init__(self, hass: HomeAssistant, entry: OreiConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.client = create_client(entry.data)
        self.data = MatrixState()
        self.matrix_device_id: str | None = None
        self._polls_until_full = 0

    def input_name(self, port: int) -> str:
        """Return the name the user gave an input."""
        names = self.config_entry.options.get(CONF_INPUTS, {})
        return names.get(str(port), f"Input {port}")

    def output_name(self, port: int) -> str:
        """Return the name the user gave an output."""
        names = self.config_entry.options.get(CONF_OUTPUTS, {})
        return names.get(str(port), f"Output {port}")

    async def _async_update_data(self) -> MatrixState:
        was_on = self.data.power
        full = self._polls_until_full <= 0 or not was_on
        try:
            state = await self.client.get_state(self.data, full)
        except OreiError as err:
            self._polls_until_full = 0
            raise UpdateFailed(str(err)) from err
        self._polls_until_full = SETTINGS_EVERY if full else self._polls_until_full - 1
        return state

    async def async_refresh_all(self) -> None:
        """Read everything again soon, settings included."""
        self._polls_until_full = 0
        await self.async_request_refresh()

    async def async_call[T](self, action: Awaitable[T]) -> T:
        """Await a client call, turning its errors into Home Assistant's."""
        try:
            return await action
        except OreiError as err:
            raise HomeAssistantError(f"OREI matrix: {err}") from err

    async def async_set(self, setting: str, value: int, port: int = ALL) -> None:
        """Change a setting. Shows only what the matrix confirmed."""
        values = await self.async_call(self.client.set(setting, value, port))
        self.async_set_updated_data(self.data.updated(setting, values))
