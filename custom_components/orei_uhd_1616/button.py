"""Buttons for presets and maintenance."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import (
    ButtonDeviceClass,
    ButtonEntity,
    ButtonEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import protocol as p
from .client import OreiClient
from .const import PRESETS
from .coordinator import OreiConfigEntry
from .entity import OreiEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class OreiButtonDescription(ButtonEntityDescription):
    """Describes a button."""

    press: Callable[[OreiClient], Awaitable[object]]
    preset: int | None = None


def _preset_button(action: str, preset: int) -> OreiButtonDescription:
    # Saving and clearing overwrite a preset, so they are off until enabled
    is_recall = action == "recall"
    return OreiButtonDescription(
        key=f"{action}_preset_{preset}",
        translation_key=f"{action}_preset",
        entity_category=None if is_recall else EntityCategory.CONFIG,
        entity_registry_enabled_default=is_recall,
        press=lambda client: client.preset(action, preset),
        preset=preset,
    )


BUTTONS = (
    OreiButtonDescription(
        key="reboot",
        device_class=ButtonDeviceClass.RESTART,
        entity_category=EntityCategory.CONFIG,
        press=lambda client: client.send(p.REBOOT),
    ),
    OreiButtonDescription(
        key="network_reboot",
        translation_key="network_reboot",
        entity_category=EntityCategory.CONFIG,
        press=lambda client: client.send(p.NETWORK_REBOOT),
    ),
    OreiButtonDescription(
        key="factory_reset",
        translation_key="factory_reset",
        entity_category=EntityCategory.CONFIG,
        entity_registry_enabled_default=False,
        press=lambda client: client.send(p.FACTORY_RESET),
    ),
    *(
        _preset_button(action, preset)
        for action in ("recall", "save", "clear")
        for preset in PRESETS
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OreiConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the buttons."""
    async_add_entities(
        OreiButton(entry.runtime_data, description.key, description)
        for description in BUTTONS
    )


class OreiButton(OreiEntity, ButtonEntity):
    """Sends one command."""

    entity_description: OreiButtonDescription

    @property
    def translation_placeholders(self) -> dict[str, str]:
        """Return the preset number for the name."""
        preset = self.entity_description.preset
        return {} if preset is None else {"preset": str(preset)}

    async def async_press(self) -> None:
        """Send the command, then read what it changed."""
        client = self.coordinator.client
        await self.coordinator.async_call(self.entity_description.press(client))
        await self.coordinator.async_refresh_all()
