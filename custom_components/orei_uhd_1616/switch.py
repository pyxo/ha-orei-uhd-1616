"""Switches for the matrix and its outputs."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import protocol as p
from .const import PORTS
from .coordinator import OreiConfigEntry, OreiCoordinator
from .entity import OreiEntity, OreiPortEntity, SettingMixin

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OreiConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the switches."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            OreiPowerSwitch(coordinator),
            OreiMatrixSwitch(coordinator, p.BEEP),
            OreiMatrixSwitch(coordinator, p.LOCK),
            *(
                OreiOutputSwitch(coordinator, port, setting)
                for port in PORTS
                for setting in (p.STREAM, p.ARC)
            ),
        ]
    )


class _OreiSwitch(SettingMixin, SwitchEntity):
    _attr_entity_category = EntityCategory.CONFIG

    @property
    def is_on(self) -> bool | None:
        """Return the reported state."""
        return self._value  # type: ignore[return-value]

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn on."""
        await self._async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn off."""
        await self._async_set(False)


class OreiMatrixSwitch(_OreiSwitch, OreiEntity):
    """A switch for the whole matrix."""

    def __init__(self, coordinator: OreiCoordinator, setting: str) -> None:
        """Initialize the switch."""
        super().__init__(coordinator, setting)
        self._setting = setting
        self._attr_translation_key = setting


class OreiPowerSwitch(OreiMatrixSwitch):
    """Takes the matrix in and out of standby."""

    _attr_entity_category = None

    def __init__(self, coordinator: OreiCoordinator) -> None:
        """Initialize the switch."""
        super().__init__(coordinator, p.POWER)

    @property
    def available(self) -> bool:
        """Stay available in standby, unlike the other settings."""
        return self.coordinator.last_update_success

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the matrix on, then read what standby hid."""
        await super().async_turn_on()
        await self.coordinator.async_refresh_all()


class OreiOutputSwitch(_OreiSwitch, OreiPortEntity):
    """A switch for one output."""

    def __init__(self, coordinator: OreiCoordinator, port: int, setting: str) -> None:
        """Initialize the switch."""
        super().__init__(coordinator, "output", port, setting)
        self._setting = setting
        self._attr_translation_key = setting
