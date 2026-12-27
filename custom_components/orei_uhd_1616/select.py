"""Selects for EDID, scaler mode and the front display."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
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
    """Add the selects."""
    coordinator = entry.runtime_data
    async_add_entities(
        [
            OreiLcdSelect(coordinator),
            *(
                OreiPortSelect(coordinator, "input", port, p.EDID, p.EDID_MODES)
                for port in PORTS
            ),
            *(
                OreiPortSelect(coordinator, "output", port, p.SCALER, p.SCALER_MODES)
                for port in PORTS
            ),
        ]
    )


class _OreiSelect(SettingMixin, SelectEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _modes: dict[int, str]

    def _set_up(self, setting: str, modes: dict[int, str]) -> None:
        self._setting = setting
        self._modes = modes
        self._attr_translation_key = setting
        self._attr_options = list(modes.values())

    @property
    def current_option(self) -> str | None:
        """Return the reported mode."""
        return self._modes.get(self._value)  # type: ignore[arg-type]

    async def async_select_option(self, option: str) -> None:
        """Change the mode."""
        mode = next(number for number, name in self._modes.items() if name == option)
        await self._async_set(mode)


class OreiLcdSelect(_OreiSelect, OreiEntity):
    """How long the front display stays on."""

    def __init__(self, coordinator: OreiCoordinator) -> None:
        """Initialize the select."""
        super().__init__(coordinator, p.LCD)
        self._set_up(p.LCD, p.LCD_MODES)


class OreiPortSelect(_OreiSelect, OreiPortEntity):
    """A mode of one input or output."""

    def __init__(
        self,
        coordinator: OreiCoordinator,
        kind: str,
        port: int,
        setting: str,
        modes: dict[int, str],
    ) -> None:
        """Initialize the select."""
        super().__init__(coordinator, kind, port, setting)
        self._set_up(setting, modes)
