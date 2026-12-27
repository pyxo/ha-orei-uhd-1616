"""Raw replies of the matrix, to compare with the manual."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from . import protocol as p
from .client import OreiError
from .coordinator import OreiConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: OreiConfigEntry
) -> dict[str, Any]:
    """Send every read command. Network details are left out."""
    client = entry.runtime_data.client
    replies: dict[str, str] = {}
    queries = [setting.query for setting in p.SETTINGS.values()]
    for command in (p.GET_MODEL, p.GET_FIRMWARE, *queries):
        try:
            replies[command] = await client.send(command)
        except OreiError as err:
            replies[command] = f"error: {err}"
    return {"options": dict(entry.options), "replies": replies}
