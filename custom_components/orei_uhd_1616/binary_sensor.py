"""Whether something is connected to each input and output."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import protocol as p
from .const import PORTS
from .coordinator import OreiConfigEntry, OreiCoordinator
from .entity import OreiPortEntity, SettingMixin

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OreiConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the connection sensors."""
    async_add_entities(
        OreiLink(entry.runtime_data, kind, port, setting)
        for kind, setting in (("input", p.INPUT_LINK), ("output", p.OUTPUT_LINK))
        for port in PORTS
    )


class OreiLink(SettingMixin, OreiPortEntity, BinarySensorEntity):
    """The connection status of one port."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(
        self, coordinator: OreiCoordinator, kind: str, port: int, setting: str
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, kind, port, "link")
        self._setting = setting

    @property
    def is_on(self) -> bool | None:
        """Return whether something is connected."""
        return self._value  # type: ignore[return-value]
