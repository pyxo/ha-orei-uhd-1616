"""The network settings of the matrix."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import protocol as p
from .coordinator import OreiConfigEntry, OreiCoordinator
from .entity import OreiEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OreiConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the network sensors."""
    async_add_entities(
        OreiNetworkSensor(entry.runtime_data, key) for key in p.NETWORK_COMMANDS
    )


class OreiNetworkSensor(OreiEntity, SensorEntity):
    """One network setting."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: OreiCoordinator, key: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, key)
        self._key = key
        self._attr_translation_key = key

    @property
    def native_value(self) -> str | None:
        """Return the reported setting."""
        return self.coordinator.data.network.get(self._key)
