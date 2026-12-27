"""The OREI UHD-1616 HDMI matrix integration."""

from __future__ import annotations

from homeassistant.components.usb import async_find_moved_serial_port
from homeassistant.const import CONF_DEVICE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .coordinator import OreiConfigEntry, OreiCoordinator
from .entity import matrix_device_info
from .services import async_setup_services

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.MEDIA_PLAYER,
    Platform.REMOTE,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: OreiConfigEntry) -> bool:
    """Set up a matrix."""
    if (device := entry.data.get(CONF_DEVICE)) and (
        moved := async_find_moved_serial_port(hass, device)
    ):
        # The same adapter, now reached another way, such as through a serial proxy
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_DEVICE: moved}
        )

    coordinator = OreiCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()

    # The input and output devices link to this one, so it has to exist first
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, **matrix_device_info(coordinator)
    )
    coordinator.matrix_device_id = device.id

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: OreiConfigEntry) -> bool:
    """Unload a matrix."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
