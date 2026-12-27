"""A remote for the device on each input and output, over CEC."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from typing import Any

from homeassistant.components.remote import (
    ATTR_DELAY_SECS,
    ATTR_NUM_REPEATS,
    DEFAULT_DELAY_SECS,
    RemoteEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import protocol as p
from .const import PORTS
from .coordinator import OreiConfigEntry, OreiCoordinator
from .entity import OreiPortEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OreiConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the remotes."""
    async_add_entities(
        OreiCecRemote(entry.runtime_data, kind, port)
        for kind in ("input", "output")
        for port in PORTS
    )


class OreiCecRemote(OreiPortEntity, RemoteEntity):
    """Sends CEC commands. CEC gives no feedback, so the state is unknown."""

    _attr_translation_key = "cec"
    _attr_assumed_state = True
    _attr_is_on = None

    def __init__(self, coordinator: OreiCoordinator, kind: str, port: int) -> None:
        """Initialize the remote."""
        super().__init__(coordinator, kind, port, "cec")
        self._is_output = kind == "output"
        self._commands = (
            p.CEC_OUTPUT_COMMANDS if self._is_output else p.CEC_INPUT_COMMANDS
        )
        self._attr_extra_state_attributes = {"commands": list(self._commands)}

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the device on."""
        await self._async_send("on")

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the device off."""
        await self._async_send("off")

    async def async_send_command(self, command: Iterable[str], **kwargs: Any) -> None:
        """Send CEC commands."""
        commands = list(command)
        if unknown := [item for item in commands if item not in self._commands]:
            raise ServiceValidationError(
                f"Unknown CEC command {', '.join(unknown)}. "
                f"Use one of: {', '.join(self._commands)}"
            )
        delay = kwargs.get(ATTR_DELAY_SECS, DEFAULT_DELAY_SECS)
        queue = commands * kwargs.get(ATTR_NUM_REPEATS, 1)
        for index, item in enumerate(queue):
            if index:
                await asyncio.sleep(delay)
            await self._async_send(item)

    async def _async_send(self, command: str) -> None:
        await self.coordinator.async_call(
            self.coordinator.client.send_cec(self._is_output, self._port, command)
        )
