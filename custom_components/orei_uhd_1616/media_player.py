"""A media player for each output, to pick its source."""

from __future__ import annotations

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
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
    """Add the media players."""
    async_add_entities(OreiOutput(entry.runtime_data, port) for port in PORTS)


class OreiOutput(OreiPortEntity, MediaPlayerEntity):
    """One output. Volume goes to the display over CEC."""

    _attr_name = None
    _attr_device_class = MediaPlayerDeviceClass.TV
    _attr_supported_features = (
        MediaPlayerEntityFeature.SELECT_SOURCE | MediaPlayerEntityFeature.VOLUME_STEP
    )

    def __init__(self, coordinator: OreiCoordinator, port: int) -> None:
        """Initialize the media player."""
        super().__init__(coordinator, "output", port, "media_player")
        self._attr_source_list = [coordinator.input_name(number) for number in PORTS]

    @property
    def state(self) -> MediaPlayerState:
        """Return on, or off when the matrix is in standby."""
        if self.coordinator.data.power:
            return MediaPlayerState.ON
        return MediaPlayerState.OFF

    @property
    def source(self) -> str | None:
        """Return the name of the input this output shows."""
        number = self.coordinator.data.get(p.ROUTE, self._port)
        return self.coordinator.input_name(number) if number in PORTS else None

    async def async_select_source(self, source: str) -> None:
        """Show another input."""
        if source not in self.source_list:
            raise ServiceValidationError(
                f"Unknown source {source!r}. Use one of: {', '.join(self.source_list)}"
            )
        if not self.coordinator.data.power:
            raise ServiceValidationError("The matrix is in standby. Turn it on first.")
        number = self.source_list.index(source) + 1
        await self.coordinator.async_set(p.ROUTE, number, self._port)

    async def async_volume_up(self) -> None:
        """Turn the display's volume up."""
        await self._async_cec("vol+")

    async def async_volume_down(self) -> None:
        """Turn the display's volume down."""
        await self._async_cec("vol-")

    async def _async_cec(self, command: str) -> None:
        await self.coordinator.async_call(
            self.coordinator.client.send_cec(True, self._port, command)
        )
