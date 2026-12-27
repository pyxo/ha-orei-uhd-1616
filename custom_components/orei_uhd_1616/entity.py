"""Base entities."""

from __future__ import annotations

from homeassistant.const import CONF_HOST
from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, MODEL
from .coordinator import OreiCoordinator


def matrix_device_info(coordinator: OreiCoordinator) -> DeviceInfo:
    """Describe the matrix itself."""
    entry = coordinator.config_entry
    info = DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        manufacturer="OREI",
        model=MODEL,
        name=entry.title,
        sw_version=coordinator.data.firmware,
    )
    if host := entry.data.get(CONF_HOST):
        info["configuration_url"] = f"http://{host}"
    if entry.unique_id:
        info["connections"] = {(CONNECTION_NETWORK_MAC, entry.unique_id)}
    return info


class OreiEntity(CoordinatorEntity[OreiCoordinator]):
    """An entity of the matrix itself."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: OreiCoordinator,
        key: str,
        description: EntityDescription | None = None,
    ) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        if description:
            self.entity_description = description
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{key}"
        self._attr_device_info = matrix_device_info(coordinator)


class OreiPortEntity(OreiEntity):
    """An entity of one input or output, each of which is its own device."""

    def __init__(
        self,
        coordinator: OreiCoordinator,
        kind: str,
        port: int,
        key: str,
        description: EntityDescription | None = None,
    ) -> None:
        """Initialize the entity. Kind is "input" or "output"."""
        device = f"{kind}_{port}"
        super().__init__(coordinator, f"{device}_{key}", description)
        self._port = port
        name = coordinator.input_name if kind == "input" else coordinator.output_name
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{coordinator.config_entry.entry_id}_{device}")},
            manufacturer="OREI",
            model=f"{MODEL} {kind} {port}",
            name=name(port),
            via_device_id=coordinator.matrix_device_id,
        )


class SettingMixin:
    """For entities that show one setting of the matrix."""

    coordinator: OreiCoordinator
    _port = 0
    _setting: str

    @property
    def _value(self) -> int | bool | None:
        return self.coordinator.data.get(self._setting, self._port)

    @property
    def available(self) -> bool:
        """Settings cannot be read or changed in standby."""
        return (
            super().available  # type: ignore[misc]
            and self.coordinator.data.power
            and self._value is not None
        )

    async def _async_set(self, value: int) -> None:
        await self.coordinator.async_set(self._setting, value, self._port)
